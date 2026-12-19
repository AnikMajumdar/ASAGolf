import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from asa_golf.ingest import load_roster, match_roster
from asa_golf.schemas import AliasRegistry

ROSTERS = Path(__file__).resolve().parents[1] / "data/roster"


def test_every_official_roster_loads_with_canonical_identities():
    seasons = {}
    for path in sorted(ROSTERS.glob("ucdavis_womens_golf_*.json")):
        roster = load_roster(path)
        assert path.name == f"ucdavis_womens_golf_{roster.season}.json"
        assert roster.source_url.startswith("https://ucdavisaggies.com/sports/womens-golf/roster")
        assert all(p.profile_url.startswith("https://ucdavisaggies.com/") for p in roster.players)
        seasons[roster.season] = {p.full_name for p in roster.players}
    assert sorted(seasons) == ["2021-22", "2022-23", "2023-24", "2024-25", "2025-26", "2026-27"]
    assert "Yu Bai" in seasons["2026-27"]
    assert 'Yu "Yoyo" Bai' not in set().union(*seasons.values())


def test_aliases_come_from_the_registry_in_every_season():
    for season in ("2021-22", "2023-24", "2024-25"):
        roster = load_roster(ROSTERS / f"ucdavis_womens_golf_{season}.json")
        assert match_roster("Elvira Rastvortseva", roster).full_name == "Elle Rastvortseva"
        assert match_roster("Abigail Leighton", roster).full_name == "Abby Leighton"
    later = load_roster(ROSTERS / "ucdavis_womens_golf_2025-26.json")
    assert match_roster('Yu "Yoyo" Bai', later).full_name == "Yu Bai"
    assert match_roster("Elle Rastvortseva", later) is None  # not on the 2025-26 roster
    # The 2022-23 official result PDFs print Marina Mata's full surname (approved and verified 2026-12-18).
    assert match_roster("Marina Mata De La Barata", load_roster(ROSTERS / "ucdavis_womens_golf_2022-23.json")).full_name \
        == "Marina Mata"


def test_registry_rejects_ambiguous_aliases():
    with pytest.raises(ValidationError, match="more than one player"):
        AliasRegistry(players=[{"canonical_name": "A", "aliases": ["X"]}, {"canonical_name": "B", "aliases": ["X"]}])
    with pytest.raises(ValidationError, match="also a canonical name"):
        AliasRegistry(players=[{"canonical_name": "A", "aliases": ["B"]}, {"canonical_name": "B", "aliases": ["Y"]}])


def test_roster_entries_must_resolve_to_one_canonical_player(tmp_path):
    (tmp_path / "aliases.json").write_text((ROSTERS / "aliases.json").read_text())
    roster_path = tmp_path / "roster.json"

    def write(players):
        roster_path.write_text(json.dumps({"season": "2024-25", "source_url": "https://ucdavisaggies.com/x",
                                           "players": players}))

    write([{"full_name": "Abigail Leighton"}])
    with pytest.raises(ValueError, match="is an alias"):
        load_roster(roster_path)
    write([{"full_name": "Abby Leighton", "official_name": "Elvira Rastvortseva"}])
    with pytest.raises(ValueError, match="does not resolve"):
        load_roster(roster_path)
    write([{"full_name": "Abby Leighton"}, {"full_name": "Abby Leighton"}])
    with pytest.raises(ValidationError, match="more than once"):
        load_roster(roster_path)
