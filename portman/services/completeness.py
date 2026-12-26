"""Profile completeness meter: a percentage plus suggestions for empty sections."""
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Check:
    key: str
    label: str            # suggestion text
    weight: int
    done: Callable        # profile -> bool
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


def _has_link(p):
    return bool(p.github or p.linkedin or p.website or p.links.exists())


CHECKS = [
    Check('photo', 'Add a profile photo', 10, lambda p: bool(p.profile_picture), 'edit_profile'),
    Check('headline', 'Write a headline', 10, lambda p: bool(p.headline), 'edit_profile'),
    Check('bio', 'Write a short bio', 10, lambda p: bool(p.bio), 'edit_profile'),
    Check('location', 'Add your location', 5, lambda p: bool(p.location), 'edit_profile'),
    Check('experience', 'Add work experience', 15, lambda p: p.work_experiences.exists(), 'add_work_experience'),
    Check('projects', 'Add a project', 20, lambda p: p.projects.exists(), 'add_project'),
    Check('education', 'Add your education', 10, lambda p: p.education.exists(), 'add_education'),
    Check('skills', 'Add your skills', 10, lambda p: p.skills.exists(), 'add_skill'),
    Check('links', 'Add a link (GitHub, LinkedIn or website)', 5, _has_link, 'edit_profile'),
    Check('certifications', 'Add a certification', 5, lambda p: p.certifications.exists(), 'add_certification'),
]


def compute(profile):
    total = sum(c.weight for c in CHECKS)
    earned, suggestions = 0, []
    for check in CHECKS:
        if check.done(profile):
            earned += check.weight
        else:
            suggestions.append(Suggestion(check.key, check.label, check.url_name))
    return Completeness(percent=round(100 * earned / total), suggestions=suggestions)
