"""Demo application: drafting customer-support replies with two prompt versions.

v1: short instruction prompt on a small model.
v2: adds policy text and few-shot examples, and runs on a larger model.

`SimulatedLLM` stands in for a provider API so the demo is reproducible offline. It writes a
reply from the policy snippets the prompt includes and draws latency and errors from simple
distributions per model. With a real API, only `SimulatedLLM` is replaced; tracing,
evaluation and the regression check stay the same.
"""
from __future__ import annotations

import json
import random

POLICIES = {
    "refund": "Refunds are available within 30 days of delivery and are paid to the original payment method in 5-7 business days.",
    "shipping": "Standard shipping takes 3-5 business days; express takes 1-2 business days.",
    "password": "Reset your password from the sign-in page using 'Forgot password'; the link is valid for 30 minutes.",
    "cancel": "Subscriptions can be cancelled anytime in Settings > Billing and stay active until the end of the period.",
    "damaged": "For damaged items, send a photo within 7 days and we will ship a free replacement.",
}

PROMPTS = {
    "v1": "Write a short, friendly reply to this customer message:\n{msg}",
    "v2": ("You are a support agent. Use ONLY the policy below. Be concise and specific.\n"
           "Policy:\n{policies}\n\nExamples:\nQ: My order is late\nA: Standard shipping takes 3-5 business days...\n"
           "Q: I can't log in\nA: Reset your password from the sign-in page...\n\nCustomer message:\n{msg}\nReply:"),
}


def build_prompt(version: str, msg: str) -> str:
    return PROMPTS[version].format(msg=msg, policies="\n".join(f"- {p}" for p in POLICIES.values()))


# Keyword routing used by the simulated model. Order matters: an "arrived damaged" message
# matches shipping ("arrive") first, a realistic misrouting the monitoring should catch.
INTENT_WORDS = {"refund": ["refund", "money back", "return"], "shipping": ["late", "shipping", "arrive", "delivery"],
                "password": ["password", "log in", "login"], "cancel": ["cancel", "subscription"],
                "damaged": ["damaged", "broken", "cracked"]}

# Ground truth for evaluation: the intent of each message and the fact a good reply must contain.
KEY_FACT = {"refund": "30 days", "shipping": "3-5 business days", "password": "30 minutes",
            "cancel": "Settings > Billing", "damaged": "free replacement"}


class SimulatedLLM:
    PROFILE = {"small-model": (350, 0.35, 0.02), "large-model": (900, 0.30, 0.01)}  # median ms, spread, error rate

    def __init__(self, model: str, seed: int = 0):
        self.model, self.rng = model, random.Random(seed)
        self.last_latency_ms = 0.0

    def __call__(self, prompt: str) -> str:
        med, spread, err = self.PROFILE[self.model]
        self.last_latency_ms = med * self.rng.lognormvariate(0, spread)
        if self.rng.random() < err:
            raise TimeoutError("upstream timeout")
        msg = prompt.split("message:\n")[-1].split("\nReply:")[0].lower()
        grounded = "Policy:" in prompt
        for key, words in INTENT_WORDS.items():
            if any(w in msg for w in words):
                if grounded:
                    return f"Thanks for reaching out. {POLICIES[key]} Let me know if you need anything else."
                return "Thanks for reaching out! We're sorry about that and we'll look into it right away."
        return "Thanks for your message. I'm passing this to a specialist who will follow up shortly."


GOLD = {}  # message -> intent, loaded from messages.json


def evaluate_reply(msg: str, reply: str) -> float:
    """Quality score 0-1: does the reply contain the key policy fact for the message's true intent?
    Unsupported requests should be routed to a specialist. Rule-based here; an LLM-as-a-judge
    can replace it with the same signature."""
    intent = GOLD.get(msg)
    if intent is None:
        return 1.0 if "specialist" in reply else 0.0
    return 1.0 if KEY_FACT[intent] in reply else 0.0


