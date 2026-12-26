"""Registry of the list sections edited on the dashboard.

One entry drives the generic add/edit/delete/move views, URL names
(add_<key>, edit_<key>, delete_<key>, move_<key>) and the dashboard templates.
"""
from dataclasses import dataclass

from . import forms_builder as f
from . import validators as rules
from . import models as m


@dataclass(frozen=True)
class Section:
    key: str
    title: str                 # plural heading
    label: str                 # singular noun for buttons
    model: type
    form: type
    related: str               # profile.<related> gives the items
    owner_field: str = 'profile'   # FK on the model that points at Profile
    order_field: str = 'position'

    @property
    def max_items(self):
        return rules.MAX_ITEMS.get(self.key, rules.MAX_CUSTOM_LINKS)

    def items(self, profile):
        return getattr(profile, self.related).all()

    def filter_kwargs(self, profile):
        return {self.owner_field: profile}


SECTIONS = [
    Section('work_experience', 'Work experience', 'work experience', m.WorkExperience,
            f.WorkExperienceForm, 'work_experiences', order_field='sort_order'),
    Section('project', 'Projects', 'project', m.Project, f.ProjectForm, 'projects'),
    Section('education', 'Education', 'education', m.Education, f.EducationForm, 'education',
            owner_field='user_profile'),
    Section('skill', 'Skills', 'skill', m.Skill, f.SkillForm, 'skills'),
    Section('technology', 'Tools and technologies', 'tool', m.ToolTechnology,
            f.ToolTechnologyForm, 'tools'),
    Section('language', 'Languages', 'language', m.Language, f.LanguageForm, 'languages'),
    Section('certification', 'Certifications', 'certification', m.Certification,
            f.CertificationForm, 'certifications'),
    Section('publication', 'Publications', 'publication', m.Publication,
            f.PublicationForm, 'publications'),
    Section('achievement', 'Achievements', 'achievement', m.Achievement,
            f.AchievementForm, 'achievements'),
    Section('link', 'Custom links', 'link', m.CustomLink, f.CustomLinkForm, 'links'),
]
BY_KEY = {s.key: s for s in SECTIONS}
