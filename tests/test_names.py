import pytest

from ukcb.agent.cards import load_cards
from ukcb.agent.names import CLOSE, alike, sound

SAME = """Catherine/Kathryn Sara/Sarah Ann/Anne Clark/Clarke Phillips/Philips Allan/Allen Brown/Browne
Mathew/Matthew Marc/Mark Jon/John Isabel/Isobel Alisha/Alicia Robin/Robyn Zach/Zak Grey/Gray
Pearce/Pierce Reed/Reid Sheppard/Shepherd Thompson/Thomson Steven/Stephen Sean/Shaun Davies/Davis
McLean/Maclean Rhys/Reece Nicola/Nichola Moor/Moore Hughes/Hews Bryony/Briony Louis/Lewis
Jayne/Jane Lyndsey/Lindsay Aimee/Amy Claire/Clare Holly/Hollie Callum/Calum""".split()
ONE_SOUND_APART = (
    "Mia/Nia Josh/Joss Beth/Bess Harley/Harvey Cass/Cath Dale/Gale Ruth/Russ Tina/Dina".split()
)
DIFFERENT = """Smith/Jones Emma/Oliver Peter/Rita Hannah/Harry James/Jane David/Daniel Catherine/Caroline
Reid/Rudd Patel/Potter Khan/Quinn Ellis/Wallace Megan/Morgan Owen/Evan Grace/Greg""".split()


@pytest.mark.parametrize("pair", SAME)
def test_the_same_sound_is_found_however_it_is_spelled(pair):
    assert alike(*pair.split("/")) >= 0.85


@pytest.mark.parametrize("pair", ONE_SOUND_APART)
def test_one_sound_apart_is_close_but_never_equal(pair):
    assert CLOSE <= alike(*pair.split("/")) < 1


@pytest.mark.parametrize("pair", DIFFERENT)
def test_different_names_are_left_alone(pair):
    assert alike(*pair.split("/")) < CLOSE


def test_it_does_not_matter_which_name_comes_first():
    for pair in SAME + ONE_SOUND_APART + DIFFERENT:
        a, b = pair.split("/")
        assert alike(a, b) == pytest.approx(alike(b, a))


def test_accents_and_apostrophes_make_no_difference():
    assert sound("Siân") == sound("Sian")
    assert sound("O'Brien") == sound("OBrien")


def test_every_twin_in_the_deck_is_a_real_trap():
    for card in load_cards():
        me, twin = card.person, card.twin
        assert alike(me.first_name, twin.first_name) >= CLOSE, card
        assert alike(me.last_name, twin.last_name) >= CLOSE, card
        assert me != twin
