"""Builds the ordered list of non-empty sections shown on a public portfolio (PRD U2 order).

Order after the header: job preferences, featured projects, other projects, work experience,
education, skills, tools, languages, certifications, publications, achievements.
"""
from django.db.models import Prefetch

from ..models import Project
from . import video

# (key, title) in display order; projects are split in two and handled separately
ORDER = [
    ('featured_projects', 'Featured projects'),
    ('projects', 'Projects'),
    ('work_experiences', 'Work experience'),
    ('education', 'Education'),
    ('skills', 'Skills'),
    ('tools', 'Tools and technologies'),
    ('languages', 'Languages'),
    ('certifications', 'Certifications'),
    ('publications', 'Publications'),
    ('achievements', 'Achievements'),
]


def job_preferences(profile):
    """Dict of what to show in the Job preferences section, or None when there is nothing."""
    prefs = {
        'open_to_work': profile.open_to_work,
        'locations': profile.preferred_locations,
        'remote': profile.get_remote_preference_display() if profile.remote_preference != 'any' else '',
        'salary': profile.expected_salary if profile.show_salary and profile.expected_salary else None,
        'currency': profile.salary_currency,
    }
    return prefs if any((prefs['open_to_work'], prefs['locations'], prefs['remote'], prefs['salary'])) else None


def _skills_with_proof(profile, shown):
    """Skills with `.proof`: the linked projects among those shown on the page, in page order."""
    skills = list(profile.skills.prefetch_related(Prefetch('projects', queryset=Project.objects.only('pk'))))
    for skill in skills:
        linked = {project.pk for project in skill.projects.all()}
        skill.proof = [project for project in shown if project.pk in linked]
    return skills


def portfolio_sections(profile, project_ids=None):
    """List of (key, title, items); sections without items are left out. Fixed query count.

    `project_ids` (a tailored link) limits the projects shown; None means all of them.
    """
    query = Project.objects.filter(profile=profile).prefetch_related('images')
    if project_ids is not None:
        query = query.filter(pk__in=project_ids)
    projects = list(query)
    featured = [p for p in projects if p.featured]
    others = [p for p in projects if not p.featured]
    for project in projects:
        project.video_embed = video.embed_url(project.video_url)
    # Skill proof is derived from the projects shown here, never from all of the profile's.
    by_key = {'featured_projects': featured, 'projects': others,
              'skills': _skills_with_proof(profile, featured + others)}
    result = []
    for key, title in ORDER:
        items = by_key[key] if key in by_key else list(getattr(profile, key).all())
        if items:
            result.append((key, title, items))
    return result
