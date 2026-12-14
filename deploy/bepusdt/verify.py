"""Disposable GitHub runner only. No wallets, callbacks or coins leave CI."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import time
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

# Emulate providers that reject unfiltered Transfer logs on multi-block scans.
contracts = {
    "bsc": "0x55d398326f99059ff775485246999027b3197955",
    "arbitrum": "0xfd086bc7cd5c481dcc9c85ebe478a1c0b69fcbb9",
    "polygon": "0xc2132d05d31c914a87c6611c10748aeb04b58e8f",
}
scanned = {net: threading.Event() for net in contracts}
heights = dict.fromkeys(contracts, 10000000)


class RPC(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        net = self.path.strip("/")
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if isinstance(req, list):
            reply = [{"id": r["id"], "result": {"timestamp": hex(int(time.time())),
                      "number": r["params"][0], "transactions": []}} for r in req]
        elif req["method"] == "eth_blockNumber":
            heights[net] += 5
            reply = {"id": req["id"], "result": hex(heights[net])}
        else:
            assert req["method"] == "eth_getLogs"
            filt = req["params"][0]
            addresses = filt.get("address", [])
            if (int(filt["toBlock"], 16) > int(filt["fromBlock"], 16)
                    and set(addresses).intersection(contracts.values()) == {contracts[net]}
                    and "" not in addresses):
                scanned[net].set()
            reply = {"id": req["id"], "result": []}
        body = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


gateway = subprocess.check_output(["docker", "network", "inspect", "newapi-si-database",
                                   "-f", "{{(index .IPAM.Config 0).Gateway}}"], text=True).strip()
rpc = ThreadingHTTPServer((gateway, 0), RPC)
threading.Thread(target=rpc.serve_forever, daemon=True).start()
for net in contracts:
    sql(f"UPDATE bep_conf SET v='http://{gateway}:{rpc.server_port}/{net}' WHERE k='rpc_endpoint_{net}'")
sql("UPDATE bep_wallet SET other_notify=1 WHERE trade_type IN ('usdt.bep20','usdt.polygon','usdt.arbitrum')")
deadline = time.monotonic() + 45
for net, ready in scanned.items():
    assert ready.wait(max(0, deadline - time.monotonic())), net
rpc.shutdown()
print("BSC, Arbitrum and Polygon requested multi-block logs with network-specific contracts.")
