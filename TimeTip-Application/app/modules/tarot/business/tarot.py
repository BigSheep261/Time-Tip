"""Pure data and rules for the offline Tarot reading feature.

The page deliberately keeps this module free of Qt so the deck and spread
definitions can be reused by tests or another presentation in the future.
"""
from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Iterable

from ..data.card_catalog import MAJOR_ARCANA, SUITS


@dataclass(frozen=True)
class TarotCard:
    name: str
    arcana: str
    upright: str
    reversed: str


@dataclass(frozen=True)
class TarotPosition:
    title: str
    prompt: str
    reflection: str


@dataclass(frozen=True)
class TarotSpread:
    key: str
    title: str
    description: str
    positions: tuple[TarotPosition, ...]


def _build_deck() -> tuple[TarotCard, ...]:
    cards = [TarotCard(name, "大阿卡那", upright, reversed) for name, upright, reversed in MAJOR_ARCANA]
    for suit, (theme, element, ranks) in SUITS.items():
        for rank, (upright, reversed) in ranks.items():
            cards.append(TarotCard(f"{suit}{rank}", f"小阿卡那 · {element} · {theme}", upright, reversed))
    return tuple(cards)


DECK = _build_deck()
CARD_BY_NAME = {card.name: card for card in DECK}

SPREADS = (
    TarotSpread("single", "单张指引", "聚焦今天或当前问题的一条提示", (
        TarotPosition("核心指引", "此刻最值得留意的主题是什么？", "把这张牌的提醒转成今天可以完成的一件小事，留意实际行动带来的感受。"),
    )),
    TarotSpread("timeline", "时间三张牌", "回看过去，理解现在，观察趋势", (
        TarotPosition("过去", "哪些经历把你带到了这里？", "回看与你的经历相符的部分，分清值得保留的经验和可以停止重复的模式。"),
        TarotPosition("现在", "此刻的核心状态是什么？", "把提示与当前正在发生的事情对照，找出一个你能够影响的环节。"),
        TarotPosition("未来", "保持当前方向，可能出现什么趋势？", "把它视为当前路径的一种可能，想想要延续哪些做法、调整哪些做法；行动改变时，走向也会改变。"),
    )),
    TarotSpread("relationship", "关系四张牌", "双方状态、关系现状与相处建议", (
        TarotPosition("你的状态", "你带着怎样的期待进入关系？", "先关注自己的期待、情绪与边界，找出你能够清楚表达的一项需要。"),
        TarotPosition("对方的状态", "你观察到了对方怎样的表现？", "以实际相处中的言行为依据，把不确定的理解变成一次沟通；这张牌不能代替对方表达真实想法。"),
        TarotPosition("关系现状", "你们之间存在怎样的互动模式？", "回顾双方反复出现的互动，看看哪些让彼此靠近，哪些需要一起调整。"),
        TarotPosition("相处建议", "什么行动有助于改善相处？", "从你能主动做到的部分开始，用一次具体交流检验这条建议是否适合你们。"),
    )),
    TarotSpread("choice", "二选一五张牌", "比较 A、B 两条路径及可能走向", (
        TarotPosition("问题核心", "这次选择真正要解决的是什么？", "先写下选择时最重要的标准，避免只被某个选项的表面吸引。"),
        TarotPosition("选择 A 的过程", "走向 A 时需要面对什么？", "把牌义对应到 A 所需的投入、资源和可能遇到的阻力，再与 B 的过程比较。"),
        TarotPosition("选择 A 的走向", "沿着 A 发展，可能怎样？", "结合 A 的过程牌，审视这个方向是否符合你的目标；牌面给出思考角度，不替你作决定。"),
        TarotPosition("选择 B 的过程", "走向 B 时需要面对什么？", "把牌义对应到 B 所需的投入、资源和可能遇到的阻力，再与 A 的过程比较。"),
        TarotPosition("选择 B 的走向", "沿着 B 发展，可能怎样？", "结合 B 的过程牌，对比两条路径的代价与期待，选择你愿意承担并能实际验证的一条。"),
    )),
    TarotSpread("celtic", "凯尔特十字", "经典十张牌，深入梳理一件事情", (
        TarotPosition("现况", "问题现在处于什么状态？", "从当前最明显的事实入手，确认这张牌对应的是哪一种体验。"),
        TarotPosition("挑战", "什么力量正在交叉影响？", "把这项主题视为需要协调的力量；有利的资源也可能因为过度使用而形成阻力。"),
        TarotPosition("根基", "哪些深层因素支撑着问题？", "留意习惯、需求或长期形成的模式，它们可能比眼前事件更值得处理。"),
        TarotPosition("过去", "最近发生了什么影响现在的事？", "回看已经发生的经历，区分历史留下的影响与现在仍然成立的事实。"),
        TarotPosition("目标与意识", "你明确期待什么？", "检查目标与实际需要是否一致，也留意理想和眼前条件之间的距离。"),
        TarotPosition("近期走向", "继续当前行动，可能出现什么？", "把这项趋势作为观察线索，并想好可以促成或调整它的一步行动。"),
        TarotPosition("你的态度", "你如何看待或应对这件事？", "观察自己的应对方式，选择一个可以改变的态度或做法。"),
        TarotPosition("外部环境", "周围的人和环境带来什么影响？", "核对可获得的支持与客观限制，向相关的人了解实际情况。"),
        TarotPosition("希望与恐惧", "你内心期待或担心什么？", "区分希望、担忧和事实，避免让某一种情绪替代判断。"),
        TarotPosition("最终走向", "持续当前方向，可能如何收束？", "把这张牌与现况和挑战一起看；这是供反思的可能走向，会随条件和行动而改变。"),
    )),
)
SPREAD_BY_KEY = {spread.key: spread for spread in SPREADS}


def draw(spread: TarotSpread, rng: random.Random | None = None) -> list[tuple[TarotCard, bool]]:
    """Draw unique cards; the bool marks a reversed orientation."""
    source = rng or random.SystemRandom()
    cards = source.sample(DECK, len(spread.positions))
    return [(card, bool(source.getrandbits(1))) for card in cards]


def orientation_label(reversed_: bool) -> str:
    return "逆位" if reversed_ else "正位"


def card_meaning(card: TarotCard, reversed_: bool) -> str:
    return card.reversed if reversed_ else card.upright


def position_interpretation(position: TarotPosition, card: TarotCard, reversed_: bool) -> str:
    meaning = card_meaning(card, reversed_).rstrip("。")
    return f"在「{position.title}」的位置，{card.name}{orientation_label(reversed_)}让你关注：{meaning}。{position.reflection}"


def reading_summary(spread: TarotSpread, drawn: Iterable[tuple[TarotCard, bool]]) -> str:
    """Tie each position to its actual meaning; orientation is not a good/bad score."""
    items = list(drawn)
    if not items:
        return "先选择一个牌阵并抽牌，给自己一点安静观察的时间。"
    if len(items) != len(spread.positions):
        raise ValueError("牌的数量必须与牌阵一致。")
    lines = [f"{position.title} · {card.name}（{orientation_label(reversed_)}）：{card_meaning(card, reversed_)}"
             for position, (card, reversed_) in zip(spread.positions, items)]
    prompts = {
        "single": "回到你的问题，选取一条有共鸣的提醒，化成今天可以尝试的小行动。",
        "timeline": "沿着过去 → 现在 → 未来阅读，找出你想延续或改变的模式，未来牌代表可调整的趋势。",
        "relationship": "先理解自己的状态，再以实际交流核对对方的表现，从相处建议中选一个双方可以尝试的行动。",
        "choice": "先看问题核心，再分别连读 A 的过程与走向、B 的过程与走向，比较投入与代价；不用正逆位数量判断哪条路更好。",
        "celtic": "先把现况与挑战一起看，再联系根基、目标和外部环境，最后用近期与最终走向检查当前行动是否符合期待。",
    }
    return "\n\n".join([*lines, prompts[spread.key]])
