"""Profile completeness meter: a percentage plus suggestions for empty sections."""
from dataclasses import dataclass
from typing import Callable

from django.db.models import Exists, OuterRef


@dataclass(frozen=True)
class Check:
    key: str
    label: str            # suggestion text
    weight: int
    done: Callable        # (profile, {relation: bool}) -> bool
    url_name: str         # where to fix it


@dataclass(frozen=True)
class Suggestion:
    key: str
    label: str
    url_name: str


@dataclass(frozen=True)
class Completeness:
    percent: int
    suggestions: list


# Relations whose emptiness is checked, fetched together in one query.
RELATIONS = ('work_experiences', 'projects', 'education', 'skills', 'certifications', 'links')


def _has_link(p, has):
    return bool(p.github or p.linkedin or p.website or has['links'])


CHECKS = [
    Check('photo', 'Add a profile photo', 10, lambda p, h: bool(p.profile_picture), 'edit_profile'),
    Check('headline', 'Write a headline', 10, lambda p, h: bool(p.headline), 'edit_profile'),
    Check('bio', 'Write a short bio', 10, lambda p, h: bool(p.bio), 'edit_profile'),
    Check('location', 'Add your location', 5, lambda p, h: bool(p.location), 'edit_profile'),
    Check('experience', 'Add work experience', 15, lambda p, h: h['work_experiences'], 'add_work_experience'),
    Check('projects', 'Add a project', 20, lambda p, h: h['projects'], 'add_project'),
    Check('education', 'Add your education', 10, lambda p, h: h['education'], 'add_education'),
    Check('skills', 'Add your skills', 10, lambda p, h: h['skills'], 'add_skill'),
    Check('links', 'Add a link (GitHub, LinkedIn or website)', 5, _has_link, 'edit_profile'),
    Check('certifications', 'Add a certification', 5, lambda p, h: h['certifications'], 'add_certification'),
]


def _has_rows(profile):
    """{relation: bool} for every relation, in a single query."""
    flags = {}
    for name in RELATIONS:
        related = getattr(type(profile), name).rel
        flags[f'has_{name}'] = Exists(related.related_model.objects.filter(
            **{related.field.name: OuterRef('pk')}))
    row = type(profile).objects.filter(pk=profile.pk).annotate(**flags).values(*flags).get()
    return {name: row[f'has_{name}'] for name in RELATIONS}


def compute(profile):
    has = _has_rows(profile)
    total = sum(c.weight for c in CHECKS)
    earned, suggestions = 0, []
    for check in CHECKS:
        if check.done(profile, has):
            earned += check.weight
        else:
            suggestions.append(Suggestion(check.key, check.label, check.url_name))
    return Completeness(percent=round(100 * earned / total), suggestions=suggestions)
