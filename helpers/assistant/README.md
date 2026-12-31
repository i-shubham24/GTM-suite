# assistant

- Pillar: shared
- Model Tier: thinker (config/routing.yaml)
- Code: `core/agent/orchestrator.py` (turns), `core/assistant/` (tools, confirmation tokens, practice rules, activity feed)

Maps chat or voice requests onto the same service functions the dashboard buttons use.

- **Real mode:** Claude tool-use loop, only when this client's Claude connection is real and healthy.
  `prompt.md` is the system prompt.
- **Practice mode:** keyword rules in `core/assistant/practice.py` pick one tool; the reply says "Practice mode".
- **Safety:** approve, reject, pause, resume, stop all sending and resume sending return a pending action.
  Only `POST /api/agent/confirm` with its token runs it. Tokens are single use, expire in 10 minutes and are
  bound to the client and the user.
- **Tests:** `tests/assistant/` (30+ scripted requests, confirmation, tokens, kill switch, activity feed, real loop).
