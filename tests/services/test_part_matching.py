"""Pairing parts by what they are called."""
import pytest

from web.services.part_matching import match_by_name, piece_number


@pytest.mark.parametrize('name, number', [
    ('R02 Middle raceway', 'R02'), ('l3 lid', 'L3'), ('R02', 'R02'),
    ('Radio strap', ''), ('Mount 3', ''), ('R2D2x thing', ''), ('', '')])
def test_piece_number(name, number):
    assert piece_number(name) == number


def test_the_same_name_or_the_same_number():
    assert match_by_name(
        {'new1': 'Radio strap', 'new2': 'L3 Right lid', 'new3': 'C1 Cover'},
        {'old1': ['Radio_Strap'], 'old2': ['L3 Left lid'], 'old4': ['R09 Floor']},
    ) == {'new1': 'old1', 'new2': 'old2'}


def test_the_same_name_comes_before_the_same_number():
    assert match_by_name({'new1': 'R1 Left', 'new2': 'R1 Right'},
                         {'old1': ['R1 Right'], 'old2': ['R1 Left']}) == {'new1': 'old2', 'new2': 'old1'}


@pytest.mark.parametrize('wanted, known', [
    ({'new1': 'R1 Left', 'new2': 'R1 Right'}, {'old': ['R1 Middle']}),
    ({'new': 'R1 Middle'}, {'old1': ['R1 Left'], 'old2': ['R1 Right']}),
    ({'new': 'Strap'}, {'old': ['Cover']}), ({'new': '!'}, {'old': ['?']}), ({}, {})])
def test_nothing_is_guessed(wanted, known):
    assert match_by_name(wanted, known) == {}
