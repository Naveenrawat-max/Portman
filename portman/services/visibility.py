"""Decide what a viewer may see of a profile. Pure rules, no HTTP."""
from dataclasses import dataclass, field

from . import sharing


@dataclass(frozen=True)
class Access:
    full: bool                 # True = whole portfolio, False = hidden card
    noindex: bool = True
    owner_banner: bool = False  # owner looking at own Hidden profile
    preview: bool = False       # owner viewing as a visitor
    via_key: bool = False
    key_attempted: bool = False
    expired: bool = False       # the key was valid once but has expired
    link: object = field(default=None, compare=False)   # the ShareLink that granted access
    expired_link: object = field(default=None, compare=False)   # still limits what an Open profile shows

    @property
    def private_cache(self):
        return self.full is False or self.noindex or self.owner_banner or self.via_key


def decide(profile, viewer, key, preview, now):
    is_owner = viewer.is_authenticated and viewer.pk == profile.user_id
    if is_owner and not preview:
        return Access(full=True, noindex=profile.visibility != 'open',
                      owner_banner=profile.visibility != 'open')
    preview = is_owner and preview
    if profile.locked_by_admin:   # an admin hide beats open visibility and every share key
        return Access(full=False, preview=preview, key_attempted=bool(key))
    link = sharing.match_key(profile, key)
    if link is not None and link.is_usable(now):
        return Access(full=True, via_key=True, key_attempted=True, preview=preview, link=link)
    expired = link is not None and link.active and link.is_expired(now)
    if profile.visibility == 'open':
        return Access(full=True, noindex=preview or bool(key), preview=preview,
                      key_attempted=bool(key), expired_link=link if expired else None)
    return Access(full=False, preview=preview, key_attempted=bool(key), expired=expired)
