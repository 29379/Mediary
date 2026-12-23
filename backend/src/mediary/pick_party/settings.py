"""PICK PARTY limits loaded from defaults/pick_party.toml."""

import tomllib
from functools import cache
from importlib import resources

from pydantic import BaseModel, ConfigDict, Field, PositiveFloat, PositiveInt

from mediary.tierlists.settings import Colour


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class PartyLimits(_Frozen):
    max_parties: PositiveInt
    max_items: PositiveInt
    description_chars: PositiveInt
    max_genres: PositiveInt
    sweep_seconds: PositiveFloat


class GuestLimits(_Frozen):
    max_body_bytes: PositiveInt
    client_rate: PositiveFloat
    client_burst: PositiveInt
    global_rate: PositiveFloat
    global_burst: PositiveInt
    max_clients: PositiveInt
    seat_cookie: str = Field(pattern=r"^[a-z_]+$")


class ResultTier(_Frozen):
    label: str = Field(min_length=1)
    colour: Colour


class ResultSettings(_Frozen):
    tiers: tuple[ResultTier, ...] = Field(min_length=5, max_length=5)
    png_title: str


class PickPartyLimits(_Frozen):
    party: PartyLimits
    guest: GuestLimits
    result: ResultSettings


@cache
def load_pick_party_settings() -> PickPartyLimits:
    text = (
        resources.files("mediary.pick_party")
        .joinpath("defaults/pick_party.toml")
        .read_text("utf-8")
    )
    return PickPartyLimits.model_validate(tomllib.loads(text))
