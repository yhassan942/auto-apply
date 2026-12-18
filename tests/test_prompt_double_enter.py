"""A question answered with Enter pressed twice quickly: the second Enter must not crash AIHawk."""

from __future__ import annotations

import asyncio

from textual.app import App
from textual.widgets import Input

from aihawk.screens import TextPrompt


class OneQuestion(App[None]):
    def __init__(self) -> None:
        super().__init__()
        self.answers: list[str | None] = []

    def on_mount(self) -> None:
        self.push_screen(TextPrompt("Where can you work without sponsorship?"), self.answers.append)


def test_a_second_submit_after_the_question_closed_is_ignored() -> None:
    async def run() -> list[str | None]:
        app = OneQuestion()
        async with app.run_test() as pilot:
            prompt = app.screen
            box = prompt.query_one(Input)
            box.value = "USA"
            await pilot.press("enter")
            await pilot.pause()
            # The same Submitted again, as a quick second Enter delivers it after the dialog closed.
            prompt.answered(Input.Submitted(box, "USA"))
            prompt.action_skip()
            await pilot.pause()
        return app.answers

    assert asyncio.run(run()) == ["USA"]
