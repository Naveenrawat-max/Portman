import datetime

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from portman import validators as v


class DateRangeTests(SimpleTestCase):
    def test_end_before_start_rejected(self):
        with self.assertRaises(ValidationError):
            v.validate_date_range(datetime.date(2020, 5, 1), datetime.date(2020, 4, 30))

    def test_equal_and_open_ended_ok(self):
        v.validate_date_range(datetime.date(2020, 5, 1), datetime.date(2020, 5, 1))
        v.validate_date_range(datetime.date(2020, 5, 1), None)
        v.validate_date_range(None, None)

    def test_year_range(self):
        v.validate_date_range(2015, 2019)
        with self.assertRaises(ValidationError):
            v.validate_date_range(2019, 2015)


class LimitTests(SimpleTestCase):
    def test_bio_and_headline(self):
        v.validate_bio('x' * 1000)
        with self.assertRaises(ValidationError):
            v.validate_bio('x' * 1001)
        v.validate_headline('x' * 120)
        with self.assertRaises(ValidationError):
            v.validate_headline('x' * 121)

    def test_years_experience(self):
        for ok in (None, 0, 60):
            v.validate_years_experience(ok)
        for bad in (-1, 61):
            with self.assertRaises(ValidationError):
                v.validate_years_experience(bad)

    def test_salary_optional_but_not_negative(self):
        v.validate_salary(None)
        v.validate_salary(0)
        with self.assertRaises(ValidationError):
            v.validate_salary(-5)

    def test_count_limits(self):
        v.validate_featured_count(2)
        with self.assertRaises(ValidationError):
            v.validate_featured_count(3)       # a 4th would exceed 3
        v.validate_image_count(5)
        with self.assertRaises(ValidationError):
            v.validate_image_count(6)
        v.validate_link_count(4)
        with self.assertRaises(ValidationError):
            v.validate_link_count(5)
