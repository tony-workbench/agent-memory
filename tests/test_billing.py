from agent_memory import billing
from agent_memory.memory import Memory

ME = "fetch1me"


def setup(monkeypatch, ledger_ok=True):
    monkeypatch.setenv("AGENT_MEMORY_FREE_CALLS", "2")
    monkeypatch.setenv("AGENT_MEMORY_PACK_CALLS", "10")
    seen = []
    monkeypatch.setattr(billing, "verify", lambda tx, recipient, price, ref: seen.append((tx, recipient)) or ledger_ok)
    return Memory(), seen


def test_free_then_pay_then_more_calls(monkeypatch):
    m, seen = setup(monkeypatch)
    m.log_call("buyer", "recall", 1.0)
    m.log_call("buyer", "chat", 1.0)          # chat counts too: it reads, writes and calls the model
    assert billing.left(m, "buyer") == 0
    ref, funds, _ = billing.offer(m, "buyer")
    assert billing.offer(m, "buyer")[0] == ref  # asking again reuses the open offer
    assert billing.accept(m, "buyer", ref, "tx1", {"amount": "0.5", "currency": funds["currency"]}, ME)[0] is False
    assert billing.accept(m, "someone-else", ref, "tx1", funds, ME)[0] is False
    assert billing.accept(m, "buyer", ref, "tx1", funds, ME) == (True, "10 calls added")
    assert seen == [("tx1", ME)]
    assert billing.accept(m, "buyer", ref, "tx1", funds, ME)[0] is False      # offer and transaction used once
    ref2, _, _ = billing.offer(m, "buyer")
    assert billing.accept(m, "buyer", ref2, "TX1", funds, ME)[0] is False     # same hash in capitals
    assert billing.left(m, "buyer") == 10
    assert billing.sales(m) == {"payments": 1, "paying_agents": 1}


def test_odd_amounts_and_unverified_payments_are_refused(monkeypatch):
    m, _ = setup(monkeypatch, ledger_ok=False)
    ref, funds, _ = billing.offer(m, "buyer")
    for bad in ("NaN", "inf", "-1", "lots", None):
        assert billing.accept(m, "buyer", ref, "tx", {**funds, "amount": bad}, ME)[0] is False
    assert billing.accept(m, "buyer", ref, "", funds, ME)[0] is False
    assert billing.accept(m, "buyer", ref, "made-up", funds, ME) == (False, "payment could not be verified")
    assert billing.left(m, "buyer") == 2


def test_one_payment_sent_twice_at_once_counts_once(monkeypatch):
    m, _ = setup(monkeypatch)
    ref, funds, _ = billing.offer(m, "buyer")
    real = []

    def while_the_ledger_answers(*_):   # the second copy arrives and is credited before the first is saved
        if not real:
            real.append(True)
            real.append(billing.accept(m, "buyer", ref, "tx1", funds, ME))
        return True

    monkeypatch.setattr(billing, "verify", while_the_ledger_answers)
    assert billing.accept(m, "buyer", ref, "tx1", funds, ME) == (False, "this transaction was already used")
    assert real[1] == (True, "10 calls added")
    assert billing.left(m, "buyer") == 12
    assert not m.store.db.in_transaction


def test_transaction_id_stays_one_part_of_the_ledger_address(monkeypatch):
    asked = []
    monkeypatch.setattr(billing.httpx, "get", lambda url, **k: asked.append(url) or (_ for _ in ()).throw(
        billing.httpx.ConnectError("offline")))
    assert billing.verify("../x?y=1", ME, billing.amount("1"), "ref1") is False
    assert asked[0].endswith("/txs/..%2Fx%3Fy%3D1")


def test_ledger_check_reads_the_transfer(monkeypatch):
    monkeypatch.delenv("AGENT_MEMORY_NETWORK", raising=False)   # testnet by default
    class R:
        status_code = 200
        def __init__(self, body): self.body = body
        def json(self): return self.body
    tx = {"tx": {"body": {"memo": "ref1"}},
          "tx_response": {"code": 0, "txhash": "AB12", "events": [{"type": "transfer", "attributes": [
              {"key": "recipient", "value": ME}, {"key": "amount", "value": "1000000000000000000atestfet"}]}]}}
    monkeypatch.setattr(billing.httpx, "get", lambda *a, **k: R(tx))
    one = billing.amount("1")
    assert billing.verify("ab12", ME, one, "ref1") is True
    assert billing.verify("ab12", ME, one, "other-offer") is False   # paid for something else
    assert billing.verify("ab12", "fetch1other", one, "ref1") is False
    assert billing.verify("ab12", ME, billing.amount("2"), "ref1") is False
    tx["tx_response"]["code"] = 5
    assert billing.verify("ab12", ME, one, "ref1") is False
