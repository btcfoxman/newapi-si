"""Disposable GitHub runner only. No wallets, callbacks or coins leave CI."""
import hashlib
import json
import os
import subprocess
import requests

assert os.environ.get("GITHUB_ACTIONS") == "true"
base = "http://127.0.0.1:3088"


def sql(statement):
    return subprocess.check_output(
        ["docker", "exec", "bep-ci-db", "psql", "-U", "postgres", "-Atc", statement],
        text=True,
    ).strip()


token = sql("SELECT v FROM bep_conf WHERE k='api_auth_token'")
assert token
methods = json.load(open("networks.json"))


def submit(order, network, bad=False, **extra):
    fields = dict(pid="1000", type=network, money="7.00", out_trade_no=order,
                  name="TUC7", notify_url="https://api.iapi.si/api/user/epay/notify",
                  return_url="https://iapi.si/usage-logs", device="pc")
    fields.update(extra)
    raw = "&".join(f"{key}={v}" for key, v in sorted(fields.items()) if v)
    fields["sign"] = "invalid" if bad else hashlib.md5((raw + token).encode()).hexdigest()
    fields["sign_type"] = "MD5"
    return requests.post(base + "/submit.php", data=fields, timeout=6, allow_redirects=False)


for language in ("en", "zh", "zh-TW", "fr", "ja", "vi", "ru"):
    labels = requests.get(f"{base}/checkout/official/assets/locales/{language}.json", timeout=5).json()
    assert labels["brandName"] == "IAPI" and labels["feeNotice"]
assert submit("bad", "usdt.trc20", bad=True).status_code == 403
assert submit("wrong", "usdt.trc20", fiat="CNY").status_code == 400
assert submit("empty", "usdt.trc20").status_code == 409
assert submit("precision", "usdt.trc20", money="1.001").status_code == 400
for i, method in enumerate(methods):
    network = method["type"]
    # Non-routable fixture, inserted only into the throwaway CI database.
    sql(f"INSERT INTO bep_wallet(name,status,address,match_addr,trade_type,created_at,updated_at) VALUES ('ci',1,'fixture{i}','fixture{i}','{network}',now(),now())")
    first = submit(f"CI{i}", network)
    assert first.status_code == 302 and "/pay/checkout/" in first.headers["Location"], (network, first.status_code)
    assert first.headers["Location"] == submit(f"CI{i}", network).headers["Location"]
    assert submit(f"blocked{i}", network).status_code == 409
    assert sql(f"SELECT fiat,crypto,money,amount,rate FROM bep_order WHERE order_id='CI{i}'") == "USD|USDT|7|7|1"
print("All ten USDT networks verified at exact parity, including duplicates and amount conflicts.")
