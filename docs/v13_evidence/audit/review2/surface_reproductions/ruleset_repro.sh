#!/bin/bash
# Synthetic: the owner's saved rule sets file holds two sets but one stray character makes it unreadable JSON (a hand edit,
# a sync conflict). Saving one more set through the page's route replaces the whole file with only the new set.
D=<scratch>/sandbox/review2-surface/account
mkdir -p $D
cat > $D/rule_sets.json <<'J'
{"My 50K": {"rules": {"starting_balance": 50000, "drawdown": {"kind": "static", "amount": 2000}}, "saved": "2026-12-01T00:00:00+00:00"},
 "My 100K": {"rules": {"starting_balance": 100000, "drawdown": {"kind": "static", "amount": 3000}}, "saved": "2026-12-01T00:00:00+00:00"},}
J
echo "--- before: GET lists:"; curl -s http://127.0.0.1:8861/api/account/rule-sets | head -c 200; echo
curl -s -X PUT http://127.0.0.1:8861/api/account/rule-sets/New -H 'Content-Type: application/json' -d '{"rules":{"starting_balance":25000,"drawdown":{"kind":"static","amount":1000}}}' | head -c 120; echo
echo "--- after: file holds:"; cat $D/rule_sets.json; echo; ls -la $D
