#!/bin/bash
B=http://127.0.0.1:8861
c(){ echo "== $1"; shift; curl -s -o /tmp/claude-501-r2s.out -w "%{http_code} " "$@"; head -c 300 /tmp/claude-501-r2s.out; echo; }
c "CSRF PUT rule set from evil origin" -X PUT $B/api/account/rule-sets/x -H 'Origin: http://evil.example' -H 'Content-Type: application/json' -d '{"rules":{"starting_balance":50000,"drawdown":{"kind":"static","amount":2000}}}'
c "CSRF Origin null" -X PUT $B/api/account/rule-sets/x -H 'Origin: null' -H 'Content-Type: application/json' -d '{"rules":{}}'
c "other local port origin" -X POST $B/api/futures/sample/load -H 'Origin: http://127.0.0.1:5173' -H 'Content-Type: application/json' -d '{"confirm":true}'
c "DNS rebinding Host" $B/api/account/rule-sets -H 'Host: evil.example:8861'
c "lab holdout from evil" -X POST $B/api/lab/findings/abc/holdout -H 'Origin: http://evil.example' -H 'Content-Type: application/json' -d '{}'
c "text/plain CSRF-style body no origin header (curl)" -X POST $B/api/futures/sample/load -H 'Content-Type: text/plain' -d '{"confirm":true}'
c "pass-rate 1e400" -X POST $B/api/account/pass-rate -H 'Content-Type: application/json' -d '{"result_id":"x","rules":{"starting_balance":50000,"drawdown":{"kind":"static","amount":2000}},"size":1e400}'
c "pass-rate starting_balance 1e308" -X POST $B/api/account/pass-rate -H 'Content-Type: application/json' -d '{"result_id":"x","rules":{"starting_balance":1e308,"profit_target":1e308,"drawdown":{"kind":"static","amount":1e308}},"size":1}'
c "monte-carlo n_sims 1e7" -X POST $B/api/account/monte-carlo -H 'Content-Type: application/json' -d '{"result_id":"x","rules":{"starting_balance":50000,"drawdown":{"kind":"static","amount":2000}},"n_sims":1e7}'
c "futures bars minutes=0" "$B/api/futures/results/000000000000/bars?date=2025-01-01&minutes=0"
c "futures bars minutes negative" "$B/api/futures/results/000000000000/bars?date=2025-01-01&minutes=-5"
c "lab findings limit huge" "$B/api/lab/findings?limit=99999999999999999999"
c "lab findings limit negative" "$B/api/lab/findings?limit=-1"
c "page-of traversal" "$B/api/lab/page-of/..%2F..%2Fetc%2Fpasswd"
c "rule set name with dotdot" -X PUT "$B/api/account/rule-sets/..%2F..%2Fx" -H 'Content-Type: application/json' -d '{"rules":{"starting_balance":50000,"drawdown":{"kind":"static","amount":2000}}}'
