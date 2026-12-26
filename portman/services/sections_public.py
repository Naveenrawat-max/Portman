"""Builds the ordered list of non-empty sections shown on a public portfolio (PRD U2 order)."""
from django.db.models import Prefetch

from ..models import Project, ProjectImage

# (key, title) in display order
ORDER = [
    ('work_experiences', 'Work experience'),
    ('projects', 'Projects'),
    ('skills', 'Skills'),
    ('tools', 'Tools and technologies'),
    ('education', 'Education'),
    ('certifications', 'Certifications'),
    ('publications', 'Publications'),
    ('achievements', 'Achievements'),
]


def portfolio_sections(profile):
    """List of (key, title, items); sections without items are left out. Fixed query count."""
    projects = Project.objects.filter(profile=profile).prefetch_related(
        Prefetch('images', queryset=ProjectImage.objects.all()))
    result = []
    for key, title in ORDER:
        items = list(projects) if key == 'projects' else list(getattr(profile, key).all())
        if key == 'projects':
            items.sort(key=lambda p: (not p.featured, p.position, p.pk))
        if items:
            result.append((key, title, items))
    return result
