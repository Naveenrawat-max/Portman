"""Ordering helpers for list sections (append at end, move up/down)."""
from django.db import transaction
from django.db.models import Max


def next_position(queryset, field='position'):
    top = queryset.aggregate(top=Max(field))['top']
    return 0 if top is None else top + 1


@transaction.atomic
def move(obj, siblings, direction, field='position'):
    """Swap `obj` with its neighbour. `siblings` is the queryset of the whole list.

    Positions are renumbered 0..n-1 first so ties and gaps cannot break the swap.
    Moving past either end is a no-op. Returns True if something moved.
    """
    if direction not in ('up', 'down'):
        raise ValueError('direction must be "up" or "down"')
    items = list(siblings.order_by(field, 'pk'))
    index = next(i for i, item in enumerate(items) if item.pk == obj.pk)
    target = index - 1 if direction == 'up' else index + 1
    if 0 <= target < len(items):
        items[index], items[target] = items[target], items[index]
    for i, item in enumerate(items):
        if getattr(item, field) != i:
            setattr(item, field, i)
            item.__class__.objects.filter(pk=item.pk).update(**{field: i})
    return 0 <= target < len(items)
