"""The link-preview fetcher: every SSRF guarantee, size/time caps and metadata parsing.

The network layer is mocked (`link_fetch._open`, `socket.getaddrinfo`); no test makes a real call.
"""
import socket
import time
from unittest import mock

from django.test import SimpleTestCase

from portman.services import link_fetch as lf

PUBLIC = '93.184.216.34'
HTML = b'<html><head><title>Hi</title></head><body></body></html>'


def addrinfo(*ips):
    def fake(host, port, *args, **kwargs):
        out = []
        for ip in ips:
            family = socket.AF_INET6 if ':' in ip else socket.AF_INET
            out.append((family, socket.SOCK_STREAM, 6, '', (ip, port or 443)))
        return out
    return fake


class FakeResp:
    def __init__(self, status=200, headers=None, body=b'', chunk_delay=0):
        self.status = status
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}
        self._body = body
        self._pos = 0
        self.delay = chunk_delay
        self.closed = False
        self.reads = 0

    def read(self, n):
        self.reads += 1
        if self.delay:
            time.sleep(self.delay)
        chunk = self._body[self._pos:self._pos + n]
        self._pos += len(chunk)
        return chunk

    def close(self):
        self.closed = True


def html_resp(body=HTML, **headers):
    h = {'Content-Type': 'text/html; charset=utf-8'}
    h.update(headers)
    return FakeResp(200, h, body)


class Net:
    """Patches DNS and the transport. `routes` maps URL -> FakeResp (or a callable)."""

    def __init__(self, routes, dns=None):
        self.routes = routes
        self.calls = []
        self.dns = dns or addrinfo(PUBLIC)

    def __enter__(self):
        self.patches = [mock.patch.object(lf.socket, 'getaddrinfo', self.dns),
                        mock.patch.object(lf, '_open', self.open)]
        for p in self.patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in self.patches:
            p.stop()

    def open(self, target, timeout, watchdog=None):
        self.calls.append(target)
        route = self.routes[target.url]
        return route() if callable(route) else route


class BlockedTargets(SimpleTestCase):
    def assert_blocked(self, url, dns=None):
        with Net({}, dns=dns) as net:
            result = lf.fetch_preview(url)
        self.assertEqual(result.status, 'blocked', url)
        self.assertEqual(net.calls, [], f'{url} must never be connected to')

    def test_loopback_and_private_literals(self):
        for host in ('localhost', '127.0.0.1', '[::1]', '10.0.0.5', '192.168.1.1', '172.16.0.1',
                     '169.254.169.254', '100.64.0.1', '0.0.0.0', '224.0.0.1', '240.0.0.1',
                     '[fe80::1]', '[fc00::1]', '[::ffff:127.0.0.1]', '[::ffff:7f00:1]',
                     '[64:ff9b::7f00:1]', '[2002:7f00:1::]', '[ff02::1]'):
            self.assert_blocked(f'http://{host}/')
            self.assert_blocked(f'https://{host}/x?y=1')

    def test_alternative_ipv4_notations(self):
        for host in ('2130706433', '0x7f000001', '0x7f.0.0.1', '0177.0.0.1', '127.1', '017700000001',
                     '0300.0250.0.1', '1.1.1'):
            self.assert_blocked(f'http://{host}/')

    def test_userinfo_rejected(self):
        self.assert_blocked('http://user:pw@example.com/')
        self.assert_blocked('http://example.com@evil.example/')
        self.assert_blocked('http://@example.com/')

    def test_ports_other_than_80_443_rejected(self):
        for url in ('http://example.com:8080/', 'https://example.com:22/', 'http://example.com:0/',
                    'https://example.com:8443/', 'http://example.com:99999/', 'http://example.com:abc/'):
            self.assert_blocked(url)

    def test_other_schemes_rejected(self):
        for url in ('ftp://example.com/', 'file:///etc/passwd', 'gopher://example.com/', 'javascript:alert(1)',
                    'data:text/html,hi', '//example.com/', 'example.com', 'http:///path', ''):
            self.assert_blocked(url)

    def test_dns_name_resolving_to_private(self):
        self.assert_blocked('http://rebind.example/', dns=addrinfo('10.1.2.3'))
        self.assert_blocked('http://rebind.example/', dns=addrinfo('::1'))
        self.assert_blocked('http://meta.example/', dns=addrinfo('169.254.169.254'))

    def test_mixed_public_and_private_answers_rejected(self):
        self.assert_blocked('http://mixed.example/', dns=addrinfo(PUBLIC, '127.0.0.1'))
        self.assert_blocked('http://mixed.example/', dns=addrinfo('127.0.0.1', PUBLIC))
        self.assert_blocked('http://mixed.example/', dns=addrinfo(PUBLIC, '::ffff:10.0.0.1'))

    def test_local_names_rejected_without_dns(self):
        for host in ('localhost.', 'foo.localhost', 'printer.local', 'db.internal', 'a..b'):
            with mock.patch.object(lf.socket, 'getaddrinfo', side_effect=AssertionError('no DNS')):
                self.assertEqual(lf.fetch_preview(f'http://{host}/').status, 'blocked', host)

    def test_redirect_to_private_is_blocked_each_hop(self):
        routes = {'http://a.example/': FakeResp(302, {'Location': 'http://127.0.0.1/admin'})}
        with Net(routes) as net:
            result = lf.fetch_preview('http://a.example/')
        self.assertEqual(result.status, 'blocked')
        self.assertEqual([c.url for c in net.calls], ['http://a.example/'])

    def test_redirect_to_name_resolving_private_is_blocked(self):
        def dns(host, port, *a, **k):
            return addrinfo('10.0.0.1' if host == 'inner.example' else PUBLIC)(host, port)
        routes = {'http://a.example/': FakeResp(301, {'Location': 'http://inner.example/'})}
        with Net(routes, dns=dns) as net:
            self.assertEqual(lf.fetch_preview('http://a.example/').status, 'blocked')
        self.assertEqual(len(net.calls), 1)

    def test_redirect_to_other_scheme_or_port_is_blocked(self):
        for loc in ('file:///etc/passwd', 'gopher://a.example/', 'http://a.example:8080/',
                    'http://u:p@a.example/'):
            routes = {'http://a.example/': FakeResp(302, {'Location': loc})}
            with Net(routes) as net:
                self.assertEqual(lf.fetch_preview('http://a.example/').status, 'blocked', loc)
            self.assertEqual(len(net.calls), 1)

    def test_dns_failure_is_a_plain_failure(self):
        with mock.patch.object(lf.socket, 'getaddrinfo', side_effect=socket.gaierror('nope')):
            self.assertEqual(lf.fetch_preview('http://nxdomain.example/').status, 'failed')


class TargetValidation(SimpleTestCase):
    def test_public_target_is_pinned_to_validated_ip(self):
        with Net({}):
            target = lf.validate_url('https://Example.COM/a/b?c=1#frag')
        self.assertEqual((target.scheme, target.host, target.ip), ('https', 'example.com', PUBLIC))
        self.assertEqual(target.path_query, '/a/b?c=1')

    def test_idna_host_is_encoded(self):
        with Net({}):
            self.assertEqual(lf.validate_url('http://bücher.example/').host, 'xn--bcher-kva.example')

    def test_ports_80_and_443_allowed(self):
        with Net({}):
            self.assertEqual(lf.validate_url('http://example.com:80/').port, 80)
            self.assertEqual(lf.validate_url('https://example.com:443/').port, 443)

    def test_ipv6_public_literal_allowed(self):
        with Net({}):
            self.assertEqual(lf.validate_url('http://[2606:4700:4700::1111]/').ip, '2606:4700:4700::1111')

    def test_connection_is_pinned_with_tls_hostname(self):
        target = lf.Target('https', 'example.com', None, PUBLIC, '/p', 'https://example.com/p')
        adapter = lf._PinnedAdapter('example.com')
        kw = adapter.poolmanager.connection_pool_kw
        self.assertEqual(kw['server_hostname'], 'example.com')
        self.assertEqual(kw['assert_hostname'], 'example.com')
        self.assertEqual(lf._pinned_url(target), f'https://{PUBLIC}/p')
        v6 = lf.Target('http', 'example.com', 80, '2606:4700::1', '/', 'http://example.com:80/')
        self.assertEqual(lf._pinned_url(v6), 'http://[2606:4700::1]:80/')

    def test_open_sends_pinned_url_host_header_and_fixed_headers(self):
        target = lf.Target('https', 'example.com', None, PUBLIC, '/p?q=1', 'https://example.com/p?q=1')
        fake = mock.Mock()
        fake.status_code, fake.headers = 200, {'Content-Type': 'text/html'}
        with mock.patch('portman.services.link_fetch.requests.Session') as session_cls:
            session = session_cls.return_value
            session.get.return_value = fake
            lf._open(target, (3, 3))
        args, kwargs = session.get.call_args
        self.assertEqual(args[0], f'https://{PUBLIC}/p?q=1')
        self.assertEqual(kwargs['headers']['Host'], 'example.com')
        self.assertEqual(kwargs['headers']['User-Agent'], 'PortmanLinkPreview/1.0')
        self.assertEqual(kwargs['headers']['Accept-Encoding'], 'identity')
        self.assertFalse(kwargs['allow_redirects'])
        self.assertTrue(kwargs['stream'])
        self.assertTrue(kwargs['verify'])
        self.assertFalse(session.trust_env)
        self.assertEqual(set(kwargs['headers']) - {'Host', 'User-Agent', 'Accept', 'Accept-Encoding'}, set())
        self.assertNotIn('auth', kwargs)
        self.assertEqual(kwargs['timeout'], (3, 3))


class Limits(SimpleTestCase):
    def test_redirects_followed_up_to_three(self):
        routes = {f'http://a.example/{i}': FakeResp(302, {'Location': f'/{i + 1}'}) for i in range(3)}
        routes['http://a.example/3'] = html_resp()
        with Net(routes):
            result = lf.fetch_preview('http://a.example/0')
        self.assertEqual(result.status, 'ok')
        self.assertEqual(result.final_url, 'http://a.example/3')

    def test_fourth_redirect_fails(self):
        routes = {f'http://a.example/{i}': FakeResp(302, {'Location': f'/{i + 1}'}) for i in range(6)}
        with Net(routes) as net:
            result = lf.fetch_preview('http://a.example/0')
        self.assertEqual(result.status, 'failed')
        self.assertEqual(len(net.calls), 4)

    def test_html_capped_at_512kb(self):
        body = b'<html><head><title>T</title>' + b'<!-- ' + b'x' * (2 * 1024 * 1024) + b' -->'
        resp = html_resp(body)
        with Net({'http://a.example/': resp}):
            result = lf.fetch_preview('http://a.example/')
        self.assertEqual(result.status, 'ok')
        self.assertLessEqual(resp._pos, lf.MAX_HTML + lf.CHUNK)
        self.assertTrue(resp.closed)

    def test_stops_reading_after_head(self):
        body = b'<html><head><title>T</title></head><body>' + b'y' * 400_000
        resp = html_resp(body)
        with Net({'http://a.example/': resp}):
            result = lf.fetch_preview('http://a.example/')
        self.assertEqual(result.title, 'T')
        self.assertLess(resp._pos, 20_000)

    def test_image_over_2mb_is_dropped_but_card_kept(self):
        page = html_resp(b'<head><title>T</title><meta property="og:image" content="/i.png"></head>')
        big = FakeResp(200, {'Content-Type': 'image/png'}, b'\x89PNG' + b'0' * (3 * 1024 * 1024))
        with Net({'http://a.example/': page, 'http://a.example/i.png': big}):
            result = lf.fetch_preview('http://a.example/')
        self.assertEqual(result.status, 'ok')
        self.assertIsNone(result.image_data)
        self.assertLessEqual(big._pos, lf.MAX_IMAGE + lf.CHUNK)

    def test_image_content_length_over_cap_not_read(self):
        page = html_resp(b'<head><meta property="og:image" content="/i.png"></head>')
        big = FakeResp(200, {'Content-Type': 'image/png', 'Content-Length': str(10 * 1024 * 1024)}, b'x')
        with Net({'http://a.example/': page, 'http://a.example/i.png': big}):
            result = lf.fetch_preview('http://a.example/')
        self.assertIsNone(result.image_data)
        self.assertEqual(big.reads, 0)

    def test_total_deadline(self):
        slow = FakeResp(200, {'Content-Type': 'text/html'}, b'<head>' + b'a' * 400_000, chunk_delay=0.05)
        with Net({'http://a.example/': slow}), mock.patch.object(lf, 'TOTAL_DEADLINE', 0.2):
            started = time.monotonic()
            result = lf.fetch_preview('http://a.example/')
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual(result.status, 'failed')
        self.assertTrue(slow.closed)

    def test_timeouts_are_set_on_the_transport(self):
        with Net({'http://a.example/': html_resp()}) as net:
            seen = []
            real = net.open
            net.open = lambda target, timeout, watchdog: (seen.append(timeout), real(target, timeout))[1]
            with mock.patch.object(lf, '_open', net.open):
                lf.fetch_preview('http://a.example/')
        connect, read = seen[0]
        self.assertEqual(connect, 3)
        self.assertLessEqual(read, 3)

    def test_transport_errors_never_raise(self):
        import requests
        for exc in (requests.ConnectTimeout('t'), requests.exceptions.SSLError('bad cert'),
                    ConnectionError('x'), OSError('y'), RuntimeError('boom')):
            with Net({'http://a.example/': mock.Mock(side_effect=exc)}):
                self.assertEqual(lf.fetch_preview('http://a.example/').status, 'failed')

    def test_compressed_responses_rejected(self):
        resp = FakeResp(200, {'Content-Type': 'text/html', 'Content-Encoding': 'gzip'}, HTML)
        with Net({'http://a.example/': resp}):
            self.assertEqual(lf.fetch_preview('http://a.example/').status, 'failed')


class ContentTypes(SimpleTestCase):
    def test_non_html_page_rejected(self):
        for ctype in ('application/pdf', 'application/json', 'image/png', 'text/plain', 'application/zip', ''):
            resp = FakeResp(200, {'Content-Type': ctype}, b'<head><title>x</title>')
            with Net({'http://a.example/': resp}):
                result = lf.fetch_preview('http://a.example/')
            self.assertEqual(result.status, 'failed', ctype)
            self.assertTrue(resp.closed)

    def test_xhtml_accepted(self):
        resp = FakeResp(200, {'Content-Type': 'application/xhtml+xml'}, b'<head><title>X</title></head>')
        with Net({'http://a.example/': resp}):
            self.assertEqual(lf.fetch_preview('http://a.example/').title, 'X')

    def test_image_types_allow_list(self):
        for ctype, ok in (('image/jpeg', True), ('image/png', True), ('image/webp', True), ('image/gif', True),
                          ('image/svg+xml', False), ('text/html', False), ('image/tiff', False)):
            page = html_resp(b'<head><meta property="og:image" content="/i"></head>')
            img = FakeResp(200, {'Content-Type': ctype}, b'DATA')
            with Net({'http://a.example/': page, 'http://a.example/i': img}):
                result = lf.fetch_preview('http://a.example/')
            self.assertEqual(result.image_data == b'DATA', ok, ctype)

    def test_image_url_goes_through_the_same_validation(self):
        page = html_resp(b'<head><title>t</title><meta property="og:image" content="http://127.0.0.1/x.png"></head>')
        with Net({'http://a.example/': page}) as net:
            result = lf.fetch_preview('http://a.example/')
        self.assertEqual(result.status, 'ok')
        self.assertIsNone(result.image_data)
        self.assertEqual(len(net.calls), 1)

    def test_http_status_mapping(self):
        for code, status in ((403, 'blocked'), (401, 'blocked'), (429, 'blocked'), (999, 'blocked'),
                             (404, 'failed'), (500, 'failed'), (204, 'failed')):
            with Net({'http://a.example/': FakeResp(code, {'Content-Type': 'text/html'}, HTML)}):
                self.assertEqual(lf.fetch_preview('http://a.example/').status, status, code)


class Parsing(SimpleTestCase):
    def parse(self, head, url='http://a.example/page'):
        with Net({url: html_resp(head.encode() if isinstance(head, str) else head)}):
            return lf.fetch_preview(url)

    def test_open_graph(self):
        r = self.parse('<head><title>Plain</title><meta property="og:title" content="OG Title">'
                       '<meta property="og:description" content="OG desc"><meta property="og:site_name" content="Site">'
                       '</head>')
        self.assertEqual((r.title, r.description, r.site_name), ('OG Title', 'OG desc', 'Site'))

    def test_twitter_and_plain_fallbacks(self):
        r = self.parse('<head><meta name="twitter:title" content="TW"><meta name="twitter:description" content="twd"></head>')
        self.assertEqual((r.title, r.description), ('TW', 'twd'))
        r = self.parse('<head><title> Just  a\n title </title><meta name="description" content="meta desc"></head>')
        self.assertEqual((r.title, r.description), ('Just a title', 'meta desc'))

    def test_relative_image_resolved_and_fetched(self):
        page = html_resp(b'<head><meta property="og:image" content="../img/a.png"></head>')
        img = FakeResp(200, {'Content-Type': 'image/png'}, b'PNGDATA')
        with Net({'http://a.example/x/page': page, 'http://a.example/img/a.png': img}):
            r = lf.fetch_preview('http://a.example/x/page')
        self.assertEqual(r.image_data, b'PNGDATA')

    def test_final_url_after_redirect(self):
        routes = {'http://a.example/old': FakeResp(301, {'Location': 'https://b.example/new'}),
                  'https://b.example/new': html_resp()}
        with Net(routes):
            self.assertEqual(lf.fetch_preview('http://a.example/old').final_url, 'https://b.example/new')

    def test_truncation_and_control_characters(self):
        r = self.parse('<head><meta property="og:title" content="' + 'a' * 1000 + '">'
                       '<meta property="og:description" content="x\u0000y\u202ez\u0007' + 'd' * 2000 + '">'
                       '<meta property="og:site_name" content="' + 's' * 500 + '"></head>')
        self.assertEqual(len(r.title), 300)
        self.assertEqual(len(r.description), 500)
        self.assertEqual(len(r.site_name), 100)
        self.assertTrue(r.description.startswith('xyz'))

    def test_markup_in_metadata_is_kept_as_plain_text(self):
        r = self.parse('<head><meta property="og:title" content="&lt;script&gt;alert(1)&lt;/script&gt;">'
                       '<meta property="og:description" content="<img src=x onerror=alert(1)>"></head>')
        self.assertEqual(r.title, '<script>alert(1)</script>')

    def test_ignores_metadata_after_head_and_survives_garbage(self):
        r = self.parse('<head><title>Real</title></head><body><title>Fake</title>'
                       '<meta property="og:title" content="Fake"></body>')
        self.assertEqual(r.title, 'Real')
        self.parse(b'\xff\xfe<<<<\x00<meta <title')
        self.assertEqual(self.parse('').status, 'ok')

    def test_image_with_bad_scheme_ignored(self):
        for src in ('javascript:alert(1)', 'data:image/png;base64,AAAA', 'file:///etc/passwd'):
            with Net({'http://a.example/p': html_resp(f'<head><meta property="og:image" content="{src}"></head>'.encode())}) as net:
                r = lf.fetch_preview('http://a.example/p')
            self.assertIsNone(r.image_data)
            self.assertEqual(len(net.calls), 1)

    def test_no_user_or_profile_data_in_requests(self):
        target = lf.Target('http', 'a.example', None, PUBLIC, '/', 'http://a.example/')
        fake = mock.Mock(status_code=200, headers={})
        with mock.patch('portman.services.link_fetch.requests.Session') as cls:
            cls.return_value.get.return_value = fake
            lf._open(target, (3, 3))
        headers = cls.return_value.get.call_args.kwargs['headers']
        self.assertNotIn('Referer', headers)
        self.assertNotIn('Cookie', headers)
        self.assertNotIn('Authorization', headers)
