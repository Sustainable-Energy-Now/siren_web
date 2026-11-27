# siren_web/templatetags/comment_tags.py
import re

from django import template

from siren_web.views.home_views import SHARED_ACCOUNTS, can_manage_comment

register = template.Library()


@register.filter
def can_manage(comment, request):
    """{% if comment|can_manage:request %} — may this visitor edit/delete/resolve it?"""
    return can_manage_comment(request, comment)


_EMAIL_SUFFIX = re.compile(r'\s*\([^()]*@[^()]*\)$')


@register.filter
def author_for(comment, request):
    """The comment's signature. Email addresses are only shown to people logged
    in with their own Siren Web account -- not to logged-out visitors or website
    members on the shared member/lapsed/subscriber accounts."""
    name = comment.author_name or ''
    user = request.user
    if user.is_authenticated and user.username not in SHARED_ACCOUNTS:
        return name
    if '@' in name and not _EMAIL_SUFFIX.search(name):
        return 'SEN member'  # signed with an email address only
    return _EMAIL_SUFFIX.sub('', name)
