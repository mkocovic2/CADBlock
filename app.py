# app.py
import os
import uuid
import hashlib
import json
import time
from flask import Flask, request, jsonify, send_from_directory, Response
from flask_cors import CORS
from blockchain import (Blockchain, SmartContractEngine, ContractTerms,
                        MilestoneDefinition, ipfs, InvoiceStatus)
from payment_wallet import PaymentSmartContract, PaymentProcessor, WalletType

app = Flask(__name__)
CORS(app)

# ─── Bootstrap ────────────────────────────────────────────────────────────────
bc      = Blockchain()
engine  = SmartContractEngine(bc)
BASE_DIR    = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR  = os.path.join(BASE_DIR, "storage")
os.makedirs(os.path.join(UPLOAD_DIR, "preview"), exist_ok=True)
os.makedirs(os.path.join(UPLOAD_DIR, "full"),    exist_ok=True)

payment_contract = PaymentSmartContract(engine)
payment_processor = PaymentProcessor(engine, payment_contract)


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _parse_terms(body: dict) -> ContractTerms:
    """Accept both frontend field names and internal field names."""
    t = body.get("terms", {})
    total_value = float(t.get("total_value") or body.get("total_value", 0))
    return ContractTerms(
        scope_of_work                  = t.get("scope_of_work") or t.get("scope", ""),
        total_value                    = total_value,
        currency                       = t.get("currency", "USD"),
        down_payment_pct               = float(t.get("down_payment_pct", 0.20)),
        late_payment_penalty_daily_pct = float(
            t.get("late_payment_penalty_daily_pct") or t.get("late_fee_pct_per_day", 0.005)
        ),
        payment_due_days               = int(t.get("payment_due_days", 14)),
        dispute_window_days            = int(t.get("dispute_window_days", 7)),
        auto_release_days              = int(t.get("auto_release_days", 30)),
        max_revisions_per_milestone    = int(
            t.get("max_revisions_per_milestone") or t.get("revision_limit", 2)
        ),
        revision_hourly_rate           = float(t.get("revision_hourly_rate", 0)),
        governing_law                  = t.get("governing_law", ""),
        ip_ownership                   = t.get("ip_ownership", "client_upon_full_payment"),
        confidential                   = bool(t.get("confidential", True)),
        notice_period_days             = int(t.get("notice_period_days", 14)),
        termination_fee_pct            = float(t.get("termination_fee_pct", 0.10)),
        warranty_days                  = int(
            t.get("warranty_days") or t.get("warranty_period_days", 30)
        ),
    )


def _parse_milestones(body: dict) -> list:
    """Accept 'milestones' or 'milestone_definitions' key."""
    raw = body.get("milestone_definitions") or body.get("milestones", [])
    return [
        MilestoneDefinition(
            id             = m["id"],
            name           = m["name"],
            description    = m.get("description", ""),
            payment_amount = float(m["payment_amount"]),
            payment_pct    = float(m.get("payment_pct", 0)),
            estimated_days = int(m.get("estimated_days", 30)),
            order          = int(m.get("order", i)),
            max_revisions  = int(m.get("max_revisions", -1)),
        )
        for i, m in enumerate(raw)
    ]


def _wallet_for(owner: str, wallet_type: WalletType):
    """Return wallet address for owner+type, creating wallet if missing."""
    w = payment_contract.get_primary_wallet(owner, wallet_type)
    if not w:
        w = payment_contract.create_wallet(owner, wallet_type)
    return w


# ─── Frontend ─────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return send_from_directory(BASE_DIR, "index.html")

@app.route("/<path:path>")
def static_files(path):
    return send_from_directory(BASE_DIR, path)


# ─── File serving by CID ──────────────────────────────────────────────────────

@app.route("/api/files/<cid>")
def serve_file(cid):
    result = ipfs.get(cid)
    if not result:
        return jsonify({"error": "File not found"}), 404
    data, filename = result
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    mime_map = {
        "pdf":  "application/pdf",
        "png":  "image/png",
        "jpg":  "image/jpeg",
        "jpeg": "image/jpeg",
        "gif":  "image/gif",
        "svg":  "image/svg+xml",
        "dwg":  "application/octet-stream",
        "dxf":  "application/octet-stream",
        "txt":  "text/plain",
        "zip":  "application/zip",
    }
    mime = mime_map.get(ext, "application/octet-stream")
    # Render in browser if possible, otherwise force download
    if mime in ("application/pdf", "image/png", "image/jpeg", "image/gif",
                "image/svg+xml", "text/plain"):
        disposition = "inline"
    else:
        disposition = f'attachment; filename="{filename}"'
    return Response(
        data,
        mimetype=mime,
        headers={"Content-Disposition": disposition}
    )


# ─── Health ───────────────────────────────────────────────────────────────────

@app.route("/api/health")
def health():
    return jsonify({
        "status": "ok",
        "chain_length": len(bc.chain),
        "chain_valid": bc.is_valid(),
        "contracts": len(engine.contracts),
        "ipfs_available": ipfs._daemon_up(),
    })


# ─── Blockchain explorer endpoints ────────────────────────────────────────────

@app.route("/api/blockchain/status")
def blockchain_status():
    return jsonify({
        "length": len(bc.chain),
        "valid": bc.is_valid(),
        "ipfs_available": ipfs._daemon_up(),
    })


@app.route("/api/blockchain")
def blockchain_full():
    return jsonify({
        "blocks": bc.to_dict(),
        "length": len(bc.chain),
        "valid": bc.is_valid(),
    })


@app.route("/api/blockchain/transactions")
def blockchain_transactions():
    limit = int(request.args.get("limit", 50))
    contract_id = request.args.get("contract_id")
    txs = bc.all_transactions()
    if contract_id:
        txs = [t for t in txs if t.get("contract_id") == contract_id]
    txs = list(reversed(txs))[:limit]
    return jsonify({"transactions": txs, "total": len(txs)})


# legacy aliases
@app.route("/api/chain")
def chain():
    return blockchain_full()

@app.route("/api/transactions")
def transactions():
    return blockchain_transactions()

@app.route("/api/ipfs/status")
def ipfs_status():
    up = ipfs._daemon_up()
    return jsonify({"daemon_running": up, "mode": "live" if up else "simulated"})


# ─── Wallets ──────────────────────────────────────────────────────────────────

@app.route("/api/wallets")
def list_wallets():
    wallets = []
    for w in payment_contract.wallets.values():
        d = w.to_dict()
        d["wallet_id"]    = w.address
        d["wallet_type"]  = w.wallet_type.value
        d["transactions"] = [
            p.to_dict() for p in payment_contract.payments.values()
            if p.from_address == w.address or p.to_address == w.address
        ]
        wallets.append(d)
    return jsonify({"wallets": wallets})


@app.route("/api/wallet/create", methods=["POST"])
def create_wallet():
    body = request.json or {}
    try:
        wallet_type = WalletType(body.get("wallet_type", "client"))
        wallet = payment_contract.create_wallet(owner=body["owner"], wallet_type=wallet_type)
        return jsonify({"success": True, "wallet": wallet.to_dict()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@app.route("/api/wallet/<address>/balance")
def get_balance(address):
    try:
        return jsonify(payment_contract.get_balance(address))
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/wallet/user/<owner>")
def get_user_wallets(owner):
    wallets = payment_contract.get_user_wallets(owner)
    return jsonify([w.to_dict() for w in wallets])


# ─── Contracts ────────────────────────────────────────────────────────────────

@app.route("/api/contracts", methods=["POST"])
def create_contract():
    body = request.json or {}
    try:
        cid = body.get("contract_id") or str(uuid.uuid4())[:8].upper()

        # Accept engineer_id/client_id or engineer/client
        engineer = body.get("engineer") or body.get("engineer_id")
        client   = body.get("client")   or body.get("client_id")
        if not engineer:
            engineer = "eng-" + str(uuid.uuid4())[:8]
        if not client:
            client = "cli-" + str(uuid.uuid4())[:8]

        terms = _parse_terms(body)
        milestone_definitions = _parse_milestones(body) or None

        contract = engine.create_contract(
            contract_id           = cid,
            engineer              = engineer,
            client                = client,
            project_name          = body["project_name"],
            terms                 = terms,
            milestone_definitions = milestone_definitions,
        )

        # Auto-create wallets for both parties
        cli_w = _wallet_for(client,   WalletType.CLIENT)
        eng_w = _wallet_for(engineer, WalletType.ENGINEER)
        # Give demo funds if wallets are new
        if cli_w.balance == 0:
            cli_w.balance = max(contract.terms.total_value * 2, 50_000)
        if eng_w.balance == 0:
            eng_w.balance = 5_000

        return jsonify({"success": True, "contract_id": cid, "contract": contract.to_dict()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@app.route("/api/contracts", methods=["GET"])
def list_contracts():
    role  = request.args.get("role")
    actor = request.args.get("actor")
    result = []
    for c in engine.contracts.values():
        if role == "engineer" and c.engineer != actor:
            continue
        if role == "client" and c.client != actor:
            continue
        result.append(c.to_dict())
    return jsonify({"contracts": result})


@app.route("/api/contracts/<contract_id>", methods=["GET"])
def get_contract(contract_id):
    try:
        return jsonify({"contract": engine.contracts[contract_id].to_dict()})
    except KeyError:
        return jsonify({"error": "Not found"}), 404


# ─── Contract Signing ─────────────────────────────────────────────────────────

@app.route("/api/contracts/<contract_id>/sign", methods=["POST"])
def sign_contract(contract_id):
    body = request.json or {}
    try:
        # Accept signer_id or actor
        actor = body.get("signer_id") or body.get("actor")
        result = engine.sign_contract(contract_id, actor=actor)
        contract = engine.contracts[contract_id]
        return jsonify({"success": True, **result, "contract": contract.to_dict()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@app.route("/api/contracts/<contract_id>/counter-propose", methods=["POST"])
def counter_propose(contract_id):
    body = request.json or {}
    try:
        actor = body.get("proposer_id") or body.get("actor")

        # Preserve the existing contract's total_value when the frontend omits it
        existing = engine.contracts.get(contract_id)
        if existing:
            terms_body = body.setdefault("terms", {})
            if not terms_body.get("total_value"):
                terms_body["total_value"] = existing.terms.total_value

        new_terms      = _parse_terms(body)
        new_milestones = _parse_milestones(body)
        result = engine.counter_propose(
            contract_id, actor=actor,
            new_terms=new_terms, new_milestones=new_milestones,
            notes=body.get("notes", ""),
        )
        contract = engine.contracts[contract_id]
        return jsonify({"success": True, **result, "contract": contract.to_dict()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


# ─── Down Payment ─────────────────────────────────────────────────────────────

@app.route("/api/contracts/<contract_id>/down-payment", methods=["POST"])
def pay_down_payment(contract_id):
    body = request.json or {}
    try:
        contract = engine.contracts.get(contract_id)
        if not contract:
            return jsonify({"error": "Contract not found"}), 404

        # Accept client_id (user identity) or client_address (wallet address)
        client_address = body.get("client_address")
        if not client_address:
            client_id = body.get("client_id") or body.get("client") or contract.client
            w = _wallet_for(client_id, WalletType.CLIENT)
            client_address = w.address

        result = payment_processor.pay_down_payment(contract_id, client_address)
        contract = engine.contracts[contract_id]
        result["contract"] = contract.to_dict()
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


# ─── Deliverable Submit & Review ──────────────────────────────────────────────

@app.route("/api/submit", methods=["POST"])
@app.route("/api/contracts/<contract_id>/submit", methods=["POST"])
def submit(contract_id=None):
    contract_id = contract_id or request.form.get("contract_id")
    engineer    = request.form.get("engineer") or request.form.get("engineer_id")
    milestone   = request.form.get("milestone") or request.form.get("milestone_id")
    file        = request.files.get("file")

    if not all([engineer, milestone, file, contract_id]):
        return jsonify({"success": False, "error": "Missing fields"}), 400

    file_data = file.read()
    filename  = file.filename
    file_hash = hashlib.sha256(file_data).hexdigest()
    local_path = os.path.join(
        UPLOAD_DIR, "full", f"{contract_id}_{milestone}_{file_hash[:8]}_{filename}"
    )
    with open(local_path, "wb") as f:
        f.write(file_data)

    try:
        result = engine.submit_deliverable(contract_id, engineer, milestone, file_data, filename)
        return jsonify({"success": True, **result})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@app.route("/api/contracts/<contract_id>/milestones/<milestone_id>/final", methods=["POST"])
def submit_final(contract_id, milestone_id):
    engineer  = request.form.get("engineer") or request.form.get("engineer_id")
    file      = request.files.get("file")

    if not all([engineer, file]):
        return jsonify({"success": False, "error": "Missing fields"}), 400

    file_data = file.read()
    filename  = file.filename
    file_hash = hashlib.sha256(file_data).hexdigest()
    local_path = os.path.join(
        UPLOAD_DIR, "full", f"{contract_id}_{milestone_id}_final_{file_hash[:8]}_{filename}"
    )
    with open(local_path, "wb") as f:
        f.write(file_data)

    try:
        result = engine.submit_final_delivery(contract_id, engineer, milestone_id, file_data, filename)
        return jsonify({"success": True, **result})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@app.route("/api/contracts/<contract_id>/review", methods=["POST"])
def review(contract_id):
    body = request.json or {}
    try:
        # Accept client_id or client
        client = body.get("client") or body.get("client_id")
        result = engine.review_deliverable(
            contract_id,
            client       = client,
            milestone_id = body["milestone"],
            decision     = body["decision"],
            notes        = body.get("notes", ""),
        )
        return jsonify({"success": True, **result})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


# ─── Change Orders ────────────────────────────────────────────────────────────

@app.route("/api/contracts/<contract_id>/change-orders", methods=["GET"])
def list_change_orders(contract_id):
    try:
        contract = engine.contracts[contract_id]
        return jsonify({"change_orders": [co.to_dict() for co in contract.change_orders.values()]})
    except KeyError:
        return jsonify({"error": "Not found"}), 404


@app.route("/api/contracts/<contract_id>/change-orders", methods=["POST"])
def propose_change_order(contract_id):
    body = request.json or {}
    try:
        # Accept proposer_id or proposer
        proposer = body.get("proposer") or body.get("proposer_id")
        # Accept cost_delta or additional_amount; days_delta or additional_days
        amount = float(body.get("additional_amount") or body.get("cost_delta", 0))
        days   = int(body.get("additional_days")   or body.get("days_delta", 0))
        # title goes into description if description not set separately
        description = body.get("description") or body.get("title", "Change Order")
        if body.get("title") and body.get("description"):
            description = f"{body['title']}\n{body['description']}"

        co = engine.propose_change_order(
            contract_id,
            proposer           = proposer,
            description        = description,
            additional_amount  = amount,
            additional_days    = days,
            affected_milestone = body.get("affected_milestone"),
        )
        return jsonify({"success": True, "change_order": co.to_dict()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@app.route("/api/contracts/<contract_id>/change-orders/<order_id>/respond", methods=["POST"])
def respond_change_order(contract_id, order_id):
    body = request.json or {}
    try:
        responder = body.get("responder") or body.get("responder_id")
        # Map "approved"→"accept", "rejected"→"reject" (frontend sends approved/rejected)
        raw_decision = body.get("decision", "")
        decision = "accept" if raw_decision in ("accept", "approved") else "reject"
        co = engine.respond_to_change_order(
            contract_id, responder=responder,
            order_id=order_id, decision=decision,
            notes=body.get("notes", ""),
        )
        return jsonify({"success": True, "change_order": co.to_dict()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@app.route("/api/contracts/<contract_id>/change-orders/<order_id>/withdraw", methods=["POST"])
def withdraw_change_order(contract_id, order_id):
    body = request.json or {}
    try:
        actor = body.get("actor") or body.get("requester_id")
        co = engine.withdraw_change_order(contract_id, actor=actor, order_id=order_id)
        return jsonify({"success": True, "change_order": co.to_dict()})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


# ─── Invoices ─────────────────────────────────────────────────────────────────

@app.route("/api/contracts/<contract_id>/invoices", methods=["GET"])
def list_invoices(contract_id):
    try:
        contract = engine.contracts[contract_id]
        invoices = []
        for inv in contract.invoices.values():
            d = inv.to_dict()
            d["late_fee_accrued"] = engine.calculate_late_fees(contract_id, inv.invoice_id)
            invoices.append(d)
        return jsonify({"invoices": invoices})
    except KeyError:
        return jsonify({"error": "Not found"}), 404


# ─── Milestone payment release (frontend-facing) ──────────────────────────────

@app.route("/api/contracts/<contract_id>/milestones/<milestone_id>/release", methods=["POST"])
def release_milestone(contract_id, milestone_id):
    """Release escrow for an approved milestone. Deposits to escrow if needed."""
    body = request.json or {}
    try:
        contract = engine.contracts.get(contract_id)
        if not contract:
            return jsonify({"error": "Contract not found"}), 404

        rec = contract.milestones.get(milestone_id)
        if not rec:
            return jsonify({"error": f"Milestone {milestone_id} not found"}), 404

        # Resolve wallet addresses from user IDs if needed
        client_address   = body.get("client_address")
        engineer_address = body.get("engineer_address")
        if not client_address:
            cli_id = body.get("client_id") or body.get("client") or contract.client
            client_address = _wallet_for(cli_id, WalletType.CLIENT).address
        if not engineer_address:
            eng_id = body.get("engineer_id") or body.get("engineer") or contract.engineer
            engineer_address = _wallet_for(eng_id, WalletType.ENGINEER).address

        # Auto-deposit to escrow if no escrow payment exists yet
        payment_key = f"{contract_id}_{milestone_id}"
        if payment_key not in payment_contract.payments:
            payment_processor.deposit_milestone_payment(
                contract_id    = contract_id,
                milestone      = milestone_id,
                client_address = client_address,
                amount         = rec.payment_amount,
            )

        result = payment_processor.release_milestone_payment(
            contract_id      = contract_id,
            milestone        = milestone_id,
            client_address   = client_address,
            engineer_address = engineer_address,
        )
        result["contract"] = contract.to_dict()
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


# ─── Termination ──────────────────────────────────────────────────────────────

@app.route("/api/contracts/<contract_id>/terminate", methods=["POST"])
def terminate(contract_id):
    body = request.json or {}
    try:
        actor = body.get("actor") or body.get("terminator_id")
        result = engine.terminate_contract(
            contract_id, actor=actor, reason=body.get("reason", "")
        )
        return jsonify({"success": True, **result})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


# ─── Access ───────────────────────────────────────────────────────────────────

@app.route("/api/contracts/<contract_id>/access/<milestone>")
def access(contract_id, milestone):
    requestor = request.args.get("requestor", "")
    try:
        result = engine.get_file_access(contract_id, milestone, requestor)
        return jsonify(result)
    except Exception as e:
        return jsonify({"error": str(e)}), 400


# ─── Legacy payment (direct confirm, no escrow) ───────────────────────────────

@app.route("/api/contracts/<contract_id>/pay", methods=["POST"])
def pay(contract_id):
    body = request.json or {}
    try:
        result = engine.confirm_payment(
            contract_id,
            client       = body["client"],
            milestone_id = body["milestone"],
            amount       = float(body.get("amount", 0)),
        )
        return jsonify({"success": True, **result})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


# ─── Escrow payment endpoints ─────────────────────────────────────────────────

@app.route("/api/contracts/<contract_id>/setup-wallets", methods=["POST"])
def setup_contract_wallets(contract_id):
    try:
        contract = engine.contracts.get(contract_id)
        if not contract:
            return jsonify({"error": "Contract not found"}), 404
        result = payment_processor.setup_wallets(contract.engineer, contract.client)
        return jsonify({"success": True, **result})
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@app.route("/api/contracts/<contract_id>/deposit", methods=["POST"])
def deposit_payment(contract_id):
    body = request.json or {}
    try:
        result = payment_processor.deposit_milestone_payment(
            contract_id    = contract_id,
            milestone      = body["milestone"],
            client_address = body["client_address"],
            amount         = float(body["amount"]),
        )
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@app.route("/api/contracts/<contract_id>/release", methods=["POST"])
def release_payment(contract_id):
    body = request.json or {}
    try:
        result = payment_processor.release_milestone_payment(
            contract_id      = contract_id,
            milestone        = body["milestone"],
            client_address   = body["client_address"],
            engineer_address = body["engineer_address"],
        )
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "error": str(e)}), 400


@app.route("/api/contracts/<contract_id>/payment-status")
def get_payment_status(contract_id):
    milestone = request.args.get("milestone")
    if not milestone:
        return jsonify({"error": "milestone parameter required"}), 400
    try:
        return jsonify(payment_processor.get_payment_status(contract_id, milestone))
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/payments/history/<contract_id>")
def get_payment_history(contract_id):
    return jsonify(payment_contract.get_payment_history(contract_id))


# ─── Demo seed ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    try:
        terms = ContractTerms(
            scope_of_work  = "Full structural engineering design for a 4-span highway bridge, "
                             "including load analysis, foundation design, and stamped drawings.",
            total_value    = 120_000.0,
            currency       = "USD",
            down_payment_pct             = 0.20,
            payment_due_days             = 14,
            max_revisions_per_milestone  = 2,
            revision_hourly_rate         = 150.0,
            governing_law                = "State of California",
            termination_fee_pct          = 0.10,
            warranty_days                = 60,
        )
        rem = terms.total_value * (1 - terms.down_payment_pct)   # 96,000
        milestones = [
            MilestoneDefinition("M1", "Schematic Design",
                "Concept drawings, site analysis, preliminary structural system selection",
                round(rem * 0.30, 2), 30.0, 28, 0),
            MilestoneDefinition("M2", "Design Development",
                "Structural calculations, member sizing, geotechnical coordination",
                round(rem * 0.25, 2), 25.0, 35, 1),
            MilestoneDefinition("M3", "Construction Documents",
                "90% drawing set, specifications, quantity take-off",
                round(rem * 0.30, 2), 30.0, 30, 2),
            MilestoneDefinition("M4", "Final Stamped Set",
                "Permit-ready stamped drawings, RFI responses included",
                round(rem * 0.15, 2), 15.0, 14, 3),
        ]
        # Correct for rounding
        total_ms = sum(m.payment_amount for m in milestones)
        milestones[-1].payment_amount += round(rem - total_ms, 2)

        engine.create_contract(
            "DEMO01", "rfirm@gmail.com", "rclient@gmail.com",
            "Highway Bridge — Route 9 Overpass", terms, milestones
        )

        eng_w = payment_contract.create_wallet("rfirm@gmail.com",  WalletType.ENGINEER)
        cli_w = payment_contract.create_wallet("rclient@gmail.com",   WalletType.CLIENT)
        cli_w.balance = 200_000.0
        eng_w.balance =  10_000.0

        print(f"  Engineer: {eng_w.address}  ${eng_w.balance:,.0f}")
        print(f"  Client:   {cli_w.address}  ${cli_w.balance:,.0f}")
        print(f"  Contract: DEMO01  (status: draft)")
    except Exception as e:
        print(f"  Demo seed: {e}")

    print("CADChain API running at http://localhost:5000")
    app.run(debug=False, port=5000)
