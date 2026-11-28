# Gabu

Six heads, one GPU.

Gabu serves the LFM3 model family (Liquid AI: text, vision, audio, omni and two decision models, all ~2B) as one
system on one consumer card: one OpenAI-compatible endpoint, the right head for each request, fast flips between
heads, and each head's state kept across flips. Targets: RTX 4070 12 GB and RTX 2060 SUPER 8 GB.

Goal: a system of small specialist models that gives better answers than one large model on the same card, at the
same or better speed and context length.

Name: a gabu is a Bunraku puppet head that a string pull flips into a demon face. One pull, a different head.

Status: stopped 2026-10-30. Start with `HANDOFF.md` (verdicts, where everything is, open items).
