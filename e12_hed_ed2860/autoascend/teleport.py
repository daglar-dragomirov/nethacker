"""Scroll preparation shared by the AutoAscend level-teleport strategies."""

import re

import nle.nethack as nh
from nle.nethack import actions as A


_WISH_GOT = re.compile(r'(?:^|\s)([a-zA-Z]) - ((?:an?|\d+) [^.]+?)\.(?=\s|$)')


def wish_receipt(message):
    """The inventory line can repeat the exact wish, e.g. 'y - 2 blessed scrolls of charging.'"""
    # hypothesis: retaining the charging scroll letter lets us recharge for a second jump out of the Valley.
    return _WISH_GOT.search(message.rpartition('For what do you wish?')[2])


def save_unholy_water(agent, scrolls, waters):
    """One dip curses the whole stack, so save the water while a second scroll is within reach."""
    # hypothesis: gathering a pair before dipping gets a priest past the Valley instead of stranding her there.
    stats = agent.blstats
    if (agent.character.role != agent.character.PRIEST or stats.dungeon_number != 0 or stats.depth > 5
            or stats.experience_level < 7 or not agent.global_logic.dive.diving
            or stats.hitpoints < max(20, stats.max_hitpoints // 3) or agent.prayer_failed
            or len(scrolls) != 1 or not waters):
        return False
    scroll, water = scrolls[0], waters[0]
    if (scroll.count != 1 or scroll.status in (scroll.BLESSED, scroll.CURSED)
            or scroll.shop_status != scroll.NOT_SHOP or water.shop_status != water.NOT_SHOP):
        return False
    if not hasattr(agent, '_scroll_search_until'):
        agent._scroll_search_until = stats.time + 5000
    return stats.time < agent._scroll_search_until


def search_for_pair(dive, route):
    """Return upstairs and collect monster drops under the normal combat and hunger priorities."""
    agent = dive.agent
    if agent.blstats.time >= getattr(agent, '_scroll_search_until', 0):
        return False

    def finished():
        return not route.tc_known(agent) or not save_unholy_water(
            agent, route.tele_scrolls(agent), route._unholy_water(agent))

    if finished():
        return False
    if agent.blstats.depth > 1:
        upstairs, _ = dive._climb_ups(agent.current_level())
        if upstairs and dive._take_stairs(upstairs, '<'):
            return True
    if not agent.inventory.gather_items().until(agent, finished).run(return_condition=True):
        dive.farm_xp()
    return True


def allow_single_identify(dive):
    """Risk single scrolls only below Medusa, with gear to identify and no quick way to dig out."""
    # hypothesis: identify escape gear before maze ambushes instead of gambling on unknown wands in melee.
    agent = dive.agent
    if agent.character.role != agent.character.PRIEST or not dive.below_medusa() or dive._dig_wand() is not None:
        return False
    return any(item.category in (nh.RING_CLASS, nh.WAND_CLASS) and not item.is_unambiguous()
               for item in agent.inventory.items)


def write_spare(agent, cursed):
    """Try once, before the first controlled jump, then let the route recheck inventory."""
    # hypothesis: copy a lone cursed teleport scroll before jumping so we can leave the Valley immediately.
    if len(cursed) != 1 or cursed[0].count != 1 or 'scroll of teleportation' not in (cursed[0].text or ''):
        return False
    prop = agent.character.prop
    if getattr(agent, '_tried_teleport_copy', False) or prop.blind or prop.hallu:
        return False

    supplies = [item for item in agent.inventory.items if item.is_unambiguous() and
                item.shop_status == item.NOT_SHOP and item.status != item.BLESSED]
    markers = [item for item in supplies if item.object.name == 'magic marker' and
               not (item.uses or '').endswith(':0')]
    blanks = [item for item in supplies if item.category == nh.SCROLL_CLASS and item.object.name == 'blank paper']
    pair = next(((marker, paper) for marker in markers for paper in blanks
                 if marker.status == marker.CURSED or paper.status == paper.CURSED), None)
    if pair is None:
        return False
    pos = agent.blstats
    if any(max(abs(monster[1] - pos.y), abs(monster[2] - pos.x)) <= 3 for monster in agent.get_visible_monsters()):
        return False

    marker_letter, paper_letter = map(agent.inventory.items.get_letter, pair)

    def write():
        if 'What do you want to use or apply?' not in agent.single_message:
            return
        yield marker_letter
        if 'What do you want to write on?' not in agent.single_message:
            return
        yield paper_letter
        if 'What type of scroll do you want to write?' in agent.single_message:
            yield from 'teleportation\r'

    agent._tried_teleport_copy = True
    with agent.atom_operation():
        agent.step(A.Command.APPLY, write())
    agent.inventory.items.update(force=True)
    return True
