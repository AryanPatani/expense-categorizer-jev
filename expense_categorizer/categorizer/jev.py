"""Adapter around TypeSafe AI's Jev. Same request as the original categorize() function."""
from __future__ import annotations

import logging
import os

from ..schemas import ModelOutput
from .base import CategorizerError

log = logging.getLogger(__name__)


class JevCategorizer:
    source = "jev"

    def __init__(self, model: str, definitions: dict[str, str], definitions_version: str = "?", client=None) -> None:
        self._model = model
        self._definitions = definitions
        self._definitions_version = definitions_version
        self._client = client  # created lazily; tests can pass a stub

    def _get_client(self):
        if self._client is None:
            if not os.getenv("TYPESAFE_API_KEY"):
                raise CategorizerError("TYPESAFE_API_KEY is not set, so live model calls are unavailable.")
            # Imported here so importing the package needs no SDK.
            from typesafe_sdk import RetryPolicy, TypeSafeClient

            # No retries: one budget reservation must equal at most one request.
            self._client = TypeSafeClient(model=self._model, retry=RetryPolicy(max_retries=0))
        return self._client

    def categorize(self, note: str, amount: int | float | None = None) -> ModelOutput:
        client = self._get_client()
        from typesafe_sdk import Choice, Noul

        state: dict = {"transaction_description": note}
        if amount is not None:
            state["amount"] = amount
        try:
            response = client.system_one(
                state=state,
                questions={
                    "category": Choice(
                        instructions="Which spending category does this transaction belong to?",
                        criteria=self._definitions,
                    ),
                    "recurring": Noul(
                        instructions="This looks like a recurring payment such as a subscription or monthly bill"
                    ),
                },
            )
            cat = response.answers["category"]
            usage = getattr(response, "usage", None)
            return ModelOutput(
                category=cat.choice,
                confidence=float(cat.confidence),
                probabilities={k: float(v) for k, v in dict(cat.probabilities).items()},
                recurring=float(response.answers["recurring"].noul),
                source="jev",
                input_tokens=getattr(usage, "input_tokens", None),
                output_tokens=getattr(usage, "output_tokens", None),
            )
        except CategorizerError:
            raise
        except Exception as exc:  # network, auth, rate limit, unexpected response shape
            log.exception("Jev request failed")
            raise CategorizerError("The categorization model request failed.") from exc

    def describe(self) -> str:
        return f"jev | model {self._model} | definitions {self._definitions_version}"
