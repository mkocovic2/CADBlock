import hashlib
import json
import time
import os
import base64
import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.backends import default_backend
from cryptography.exceptions import InvalidSignature
from dataclasses import dataclass, field, asdict
from typing import Optional, List, Dict, Any
from enum import Enum


# ─── Enums ────────────────────────────────────────────────────────────────────

class ContractStatus(str, Enum):
    DRAFT                      = "draft"
    PENDING_CLIENT_SIGNATURE   = "pending_client_signature"
    PENDING_ENGINEER_SIGNATURE = "pending_engineer_signature"
    PENDING_DOWN_PAYMENT       = "pending_down_payment"
    ACTIVE                     = "active"
    IN_REVIEW                  = "in_review"
    COMPLETED                  = "completed"
    TERMINATED                 = "terminated"

class ReviewDecision(str, Enum):
    APPROVED = "approved"
    REJECTED = "rejected"

class ChangeOrderStatus(str, Enum):
    PENDING   = "pending"
    ACCEPTED  = "accepted"
    REJECTED  = "rejected"
    WITHDRAWN = "withdrawn"

class InvoiceStatus(str, Enum):
    ISSUED  = "issued"
    PAID    = "paid"
    OVERDUE = "overdue"

class TxType(str, Enum):
    # Contract lifecycle
    CONTRACT_DRAFTED           = "contract_drafted"
    CONTRACT_SIGNED            = "contract_signed"
    CONTRACT_COUNTERED         = "contract_countered"
    CONTRACT_ACTIVATED         = "contract_activated"
    CONTRACT_TERMINATED        = "contract_terminated"
    # Deliverables
    DELIVERABLE_SUBMITTED      = "deliverable_submitted"
    DELIVERABLE_REVIEWED       = "deliverable_reviewed"
    FINAL_DELIVERY_UPLOADED    = "final_delivery_uploaded"
    # Payments
    DOWN_PAYMENT_MADE          = "down_payment_made"
    PAYMENT_CONFIRMED          = "payment_confirmed"
    ESCROW_DEPOSIT             = "escrow_deposit"
    PAYMENT_RELEASED           = "payment_released"
    PAYMENT_REFUNDED           = "payment_refunded"
    PAYMENT_DISPUTED           = "payment_disputed"
    # Change orders
    CHANGE_ORDER_PROPOSED      = "change_order_proposed"
    CHANGE_ORDER_DECIDED       = "change_order_decided"
    # Invoices
    INVOICE_ISSUED             = "invoice_issued"
    LATE_FEE_APPLIED           = "late_fee_applied"
    # Wallets
    WALLET_CREATED             = "wallet_created"


# ─── IPFS Client ──────────────────────────────────────────────────────────────

class IPFSClient:
    BASE = "http://127.0.0.1:5001/api/v0"

    def __init__(self):
        # Maps CID -> (file_data bytes, filename str) for local serving
        self._store: Dict[str, tuple] = {}

    def _daemon_up(self) -> bool:
        try:
            r = requests.post(f"{self.BASE}/id", timeout=1)
            return r.status_code == 200
        except Exception:
            return False

    def add(self, data: bytes, filename: str = "file") -> str:
        if self._daemon_up():
            try:
                r = requests.post(f"{self.BASE}/add", files={"file": (filename, data)}, timeout=10)
                cid = r.json()["Hash"]
                self._store[cid] = (data, filename)
                return cid
            except Exception:
                pass
        digest = hashlib.sha256(data).hexdigest()
        cid = "Qm" + digest[:44]
        self._store[cid] = (data, filename)
        return cid

    def pin(self, cid: str) -> bool:
        if self._daemon_up():
            try:
                requests.post(f"{self.BASE}/pin/add?arg={cid}", timeout=5)
                return True
            except Exception:
                pass
        return False

    def get(self, cid: str):
        """Return (data, filename) for a stored CID, or None if not found."""
        return self._store.get(cid)

    def gateway_url(self, cid: str) -> str:
        return f"http://127.0.0.1:8080/ipfs/{cid}"


ipfs = IPFSClient()


# ─── Cryptography ─────────────────────────────────────────────────────────────

class KeyPair:
    def __init__(self):
        self._private = rsa.generate_private_key(
            public_exponent=65537, key_size=2048, backend=default_backend()
        )
        self._public = self._private.public_key()

    def sign(self, data: bytes) -> str:
        sig = self._private.sign(data, padding.PKCS1v15(), hashes.SHA256())
        return base64.b64encode(sig).decode()

    def verify(self, data: bytes, signature: str) -> bool:
        try:
            self._public.verify(base64.b64decode(signature), data, padding.PKCS1v15(), hashes.SHA256())
            return True
        except InvalidSignature:
            return False

    @property
    def public_pem(self) -> str:
        return self._public.public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        ).decode()


# ─── Transactions ─────────────────────────────────────────────────────────────

@dataclass
class Transaction:
    tx_type: str
    contract_id: str
    actor: str
    timestamp: float = field(default_factory=time.time)
    milestone: Optional[str] = None
    file_hash: Optional[str] = None
    ipfs_cid: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    signature: Optional[str] = None
    tx_hash: Optional[str] = None

    def _payload(self) -> bytes:
        d = {k: v for k, v in asdict(self).items() if k not in ("signature", "tx_hash")}
        return json.dumps(d, sort_keys=True).encode()

    def sign(self, keypair: KeyPair):
        self.signature = keypair.sign(self._payload())
        self.tx_hash = hashlib.sha256(self._payload() + self.signature.encode()).hexdigest()

    def to_dict(self) -> dict:
        return asdict(self)


# ─── Block ────────────────────────────────────────────────────────────────────

@dataclass
class Block:
    index: int
    transactions: List[dict]
    previous_hash: str
    timestamp: float = field(default_factory=time.time)
    nonce: int = 0
    block_hash: str = ""

    def compute_hash(self) -> str:
        content = json.dumps({
            "index": self.index,
            "transactions": self.transactions,
            "previous_hash": self.previous_hash,
            "timestamp": self.timestamp,
            "nonce": self.nonce,
        }, sort_keys=True).encode()
        return hashlib.sha256(content).hexdigest()

    def mine(self, difficulty: int = 2):
        target = "0" * difficulty
        while True:
            h = self.compute_hash()
            if h.startswith(target):
                self.block_hash = h
                return
            self.nonce += 1

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "transactions": self.transactions,
            "previous_hash": self.previous_hash,
            "timestamp": self.timestamp,
            "nonce": self.nonce,
            "block_hash": self.block_hash,
        }


# ─── Blockchain ───────────────────────────────────────────────────────────────

class Blockchain:
    DIFFICULTY = 2

    def __init__(self):
        self.chain: List[Block] = []
        self.pending: List[dict] = []
        self._add_genesis()

    def _add_genesis(self):
        genesis = Block(0, [], "0" * 64)
        genesis.mine(self.DIFFICULTY)
        self.chain.append(genesis)

    @property
    def latest(self) -> Block:
        return self.chain[-1]

    def add_transaction(self, tx: Transaction, mine: bool = True):
        """Queue a transaction. If mine=True (default) immediately mine a block.
        Pass mine=False to batch multiple transactions into one block, then call
        mine() explicitly when the logical operation is complete."""
        self.pending.append(tx.to_dict())
        if mine:
            self._mine_pending()

    def mine(self):
        """Mine all pending transactions into a single block."""
        if self.pending:
            self._mine_pending()

    def _mine_pending(self):
        block = Block(
            index=len(self.chain),
            transactions=self.pending[:],
            previous_hash=self.latest.block_hash,
        )
        block.mine(self.DIFFICULTY)
        self.chain.append(block)
        self.pending = []

    def is_valid(self) -> bool:
        target = "0" * self.DIFFICULTY
        for i in range(1, len(self.chain)):
            cur, prev = self.chain[i], self.chain[i - 1]
            if cur.block_hash != cur.compute_hash():
                return False
            if cur.previous_hash != prev.block_hash:
                return False
            if not cur.block_hash.startswith(target):
                return False
        return True

    def all_transactions(self) -> List[dict]:
        txs = []
        for block in self.chain[1:]:
            txs.extend(block.transactions)
        return txs

    def to_dict(self) -> List[dict]:
        return [b.to_dict() for b in self.chain]


# ─── Contract Domain Dataclasses ──────────────────────────────────────────────

@dataclass
class ContractTerms:
    scope_of_work: str
    total_value: float
    currency: str = "USD"
    down_payment_pct: float = 0.20              # retainer paid before work begins
    late_payment_penalty_daily_pct: float = 0.005  # 0.5% per day after due date
    payment_due_days: int = 14                  # days to pay invoice after approval
    dispute_window_days: int = 7               # days client can raise dispute
    auto_release_days: int = 30                # days before escrow auto-releases
    max_revisions_per_milestone: int = 2       # free revisions included
    revision_hourly_rate: float = 0.0          # charged beyond free revisions
    governing_law: str = ""
    ip_ownership: str = "client_upon_full_payment"
    confidential: bool = True
    notice_period_days: int = 14               # required notice before termination
    termination_fee_pct: float = 0.10          # % of remaining value if terminated early
    warranty_days: int = 30                    # post-delivery support period

    def to_dict(self) -> dict:
        d = asdict(self)
        # Frontend-compatible aliases
        d["scope"]                = d["scope_of_work"]
        d["late_fee_pct_per_day"] = d["late_payment_penalty_daily_pct"]
        d["revision_limit"]       = d["max_revisions_per_milestone"]
        d["warranty_period_days"] = d["warranty_days"]
        return d


@dataclass
class MilestoneDefinition:
    id: str
    name: str
    description: str
    payment_amount: float
    payment_pct: float        # % of total contract value
    estimated_days: int
    order: int
    max_revisions: int = -1   # -1 = use contract default

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ContractSignature:
    actor: str
    role: str                 # "engineer" | "client"
    timestamp: float
    signature: str            # RSA sig over contract_hash
    public_key_pem: str
    contract_hash: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ChangeOrder:
    order_id: str
    proposed_by: str
    proposed_by_role: str
    description: str
    additional_amount: float
    additional_days: int
    affected_milestone: Optional[str]
    status: str = ChangeOrderStatus.PENDING
    proposed_at: float = field(default_factory=time.time)
    decided_at: Optional[float] = None
    decided_by: Optional[str] = None
    notes: str = ""

    def to_dict(self) -> dict:
        d = asdict(self)
        # Frontend-compatible aliases
        d["change_order_id"] = d["order_id"]
        d["cost_delta"]      = d["additional_amount"]
        d["days_delta"]      = d["additional_days"]
        d["responded_at"]    = d["decided_at"]
        d["response_notes"]  = d["notes"]
        d["title"]           = d["description"].split("\n")[0][:60] if d["description"] else ""
        return d


@dataclass
class Invoice:
    invoice_id: str
    contract_id: str
    milestone_id: str
    milestone_name: str
    amount: float
    currency: str
    issued_at: float
    due_date: float
    paid_at: Optional[float] = None
    status: str = InvoiceStatus.ISSUED
    late_fees_accrued: float = 0.0

    def to_dict(self) -> dict:
        d = asdict(self)
        d["late_fee_accrued"] = d["late_fees_accrued"]   # frontend alias
        return d


@dataclass
class MilestoneRecord:
    stage: str
    name: str = ""
    payment_amount: float = 0.0
    max_revisions: int = 2
    submitted: bool = False
    submission_hash: Optional[str] = None
    ipfs_cid: Optional[str] = None          # watermarked preview CID
    final_cid: Optional[str] = None         # final unwatermarked CID (set after payment)
    final_filename: Optional[str] = None
    final_uploaded_at: Optional[float] = None
    decision: Optional[str] = None
    paid: bool = False
    full_access: bool = False
    revision_count: int = 0
    submitted_at: Optional[float] = None
    reviewed_at: Optional[float] = None
    paid_at: Optional[float] = None
    revision_notes: List[str] = field(default_factory=list)
    invoice_id: Optional[str] = None

    def to_dict(self) -> dict:
        return asdict(self)


# ─── Engineering Contract ─────────────────────────────────────────────────────

@dataclass
class EngineeringContract:
    contract_id: str
    engineer: str
    client: str
    project_name: str
    terms: ContractTerms
    milestone_definitions: List[MilestoneDefinition]
    created_at: float = field(default_factory=time.time)
    status: str = ContractStatus.DRAFT
    signatures: Dict[str, ContractSignature] = field(default_factory=dict)
    milestones: Dict[str, MilestoneRecord] = field(default_factory=dict)
    milestone_order: List[str] = field(default_factory=list)
    change_orders: Dict[str, ChangeOrder] = field(default_factory=dict)
    invoices: Dict[str, Invoice] = field(default_factory=dict)
    down_payment_paid: bool = False
    down_payment_tx: Optional[str] = None
    contract_hash: str = ""
    amendment_history: List[dict] = field(default_factory=list)

    def __post_init__(self):
        sorted_defs = sorted(self.milestone_definitions, key=lambda m: m.order)
        self.milestone_order = [m.id for m in sorted_defs]
        if not self.milestones:
            for defn in sorted_defs:
                eff_rev = (defn.max_revisions if defn.max_revisions >= 0
                           else self.terms.max_revisions_per_milestone)
                self.milestones[defn.id] = MilestoneRecord(
                    stage=defn.id,
                    name=defn.name,
                    payment_amount=defn.payment_amount,
                    max_revisions=eff_rev,
                )
        if not self.contract_hash:
            self.contract_hash = self._compute_hash()

    def _compute_hash(self) -> str:
        content = json.dumps({
            "contract_id": self.contract_id,
            "engineer": self.engineer,
            "client": self.client,
            "project_name": self.project_name,
            "terms": self.terms.to_dict(),
            "milestones": [m.to_dict() for m in sorted(self.milestone_definitions, key=lambda x: x.order)],
        }, sort_keys=True)
        return hashlib.sha256(content.encode()).hexdigest()

    def down_payment_amount(self) -> float:
        return round(self.terms.total_value * self.terms.down_payment_pct, 2)

    def remaining_milestone_value(self) -> float:
        return round(self.terms.total_value - self.down_payment_amount(), 2)

    def both_signed(self) -> bool:
        return ("engineer" in self.signatures and "client" in self.signatures
                and self.signatures["engineer"].contract_hash == self.contract_hash
                and self.signatures["client"].contract_hash == self.contract_hash)

    def is_ready_for_work(self) -> bool:
        if not self.both_signed():
            return False
        if self.terms.down_payment_pct > 0 and not self.down_payment_paid:
            return False
        return True

    def current_milestone(self) -> Optional[str]:
        for mid in self.milestone_order:
            rec = self.milestones[mid]
            if not (rec.decision == ReviewDecision.APPROVED and rec.paid):
                return mid
        return None

    def completion_pct(self) -> float:
        paid = sum(1 for r in self.milestones.values() if r.paid)
        return round(100 * paid / len(self.milestones), 1) if self.milestones else 0.0

    def total_paid(self) -> float:
        base = self.down_payment_amount() if self.down_payment_paid else 0.0
        return round(base + sum(r.payment_amount for r in self.milestones.values() if r.paid), 2)

    def next_step(self) -> str:
        s = self.status
        if s == ContractStatus.DRAFT:
            return "Engineer must sign and send contract to client"
        if s == ContractStatus.PENDING_CLIENT_SIGNATURE:
            return "Awaiting client signature"
        if s == ContractStatus.PENDING_ENGINEER_SIGNATURE:
            return "Awaiting engineer signature on counter-proposal"
        if s == ContractStatus.PENDING_DOWN_PAYMENT:
            return (f"Client must pay {self.terms.currency} "
                    f"{self.down_payment_amount():,.2f} down payment to activate contract")
        if s == ContractStatus.ACTIVE:
            cm = self.current_milestone()
            if cm:
                return f"Engineer to submit: {self.milestones[cm].name}"
        if s == ContractStatus.IN_REVIEW:
            cm = self.current_milestone()
            if cm:
                return f"Client to review: {self.milestones[cm].name}"
        if s == ContractStatus.COMPLETED:
            return "All milestones delivered and paid. Contract complete."
        if s == ContractStatus.TERMINATED:
            return "Contract terminated."
        return ""

    def to_dict(self) -> dict:
        # milestone_records: array with milestone_id injected (frontend compatible)
        ms_records = [
            {**v.to_dict(), "milestone_id": k}
            for k, v in self.milestones.items()
        ]
        return {
            "contract_id": self.contract_id,
            "engineer": self.engineer,
            "client": self.client,
            "project_name": self.project_name,
            "terms": self.terms.to_dict(),
            # milestone_definitions dict (internal)
            "milestone_definitions": [m.to_dict() for m in self.milestone_definitions],
            # "milestones" = array of definitions (frontend uses this for display)
            "milestones": sorted(
                [m.to_dict() for m in self.milestone_definitions],
                key=lambda x: x["order"]
            ),
            # "milestone_records" = array with milestone_id (frontend uses this)
            "milestone_records": ms_records,
            "milestone_order": self.milestone_order,
            "created_at": self.created_at,
            "status": self.status,
            "total_value": self.terms.total_value,
            "contract_hash": self.contract_hash,
            "signatures": {k: v.to_dict() for k, v in self.signatures.items()},
            "change_orders": list(v.to_dict() for v in self.change_orders.values()),
            "invoices": {k: v.to_dict() for k, v in self.invoices.items()},
            "down_payment_paid": self.down_payment_paid,
            "down_payment_amount": self.down_payment_amount(),
            "down_payment_tx": self.down_payment_tx,
            "both_signed": self.both_signed(),
            "is_ready_for_work": self.is_ready_for_work(),
            "current_milestone": self.current_milestone(),
            "completion_pct": self.completion_pct(),
            "total_paid": self.total_paid(),
            "amendment_history": self.amendment_history,
            "next_step": self.next_step(),
        }


# ─── Smart Contract Engine ────────────────────────────────────────────────────

_DEFAULT_MILESTONE_PCTS = [
    ("30%", "Schematic Design",        "Initial design schematics and concept drawings",          0.30, 30, 0),
    ("60%", "Design Development",      "Developed design package with specifications",             0.20, 45, 1),
    ("90%", "Construction Documents",  "90% construction document set for review",                0.30, 30, 2),
    ("final", "Final Deliverable",     "Stamped, signed final drawings and full document set",    0.20, 14, 3),
]


class SmartContractEngine:
    def __init__(self, blockchain: Blockchain):
        self.bc = blockchain
        self.contracts: Dict[str, EngineeringContract] = {}
        self._keys: Dict[str, KeyPair] = {}

    # ── Identity ──────────────────────────────────────────────────────────────

    def register_keypair(self, actor: str, kp: KeyPair):
        self._keys[actor] = kp

    def get_keypair(self, actor: str) -> KeyPair:
        if actor not in self._keys:
            self._keys[actor] = KeyPair()
        return self._keys[actor]

    # ── Contract Drafting ─────────────────────────────────────────────────────

    def create_contract(self, contract_id: str, engineer: str, client: str,
                        project_name: str,
                        terms: Optional[ContractTerms] = None,
                        milestone_definitions: Optional[List[MilestoneDefinition]] = None
                        ) -> EngineeringContract:
        if contract_id in self.contracts:
            raise ValueError("Contract already exists")

        if terms is None:
            terms = ContractTerms(scope_of_work="", total_value=0.0)

        if not milestone_definitions:
            rem = terms.total_value * (1 - terms.down_payment_pct)
            milestone_definitions = [
                MilestoneDefinition(
                    id=mid, name=name, description=desc,
                    payment_amount=round(rem * pct, 2),
                    payment_pct=pct * 100,
                    estimated_days=days, order=order,
                )
                for mid, name, desc, pct, days, order in _DEFAULT_MILESTONE_PCTS
            ]

        # Validate amounts
        if terms.total_value > 0:
            total_ms = sum(m.payment_amount for m in milestone_definitions)
            expected = round(terms.total_value * (1 - terms.down_payment_pct), 2)
            if abs(total_ms - expected) > 0.02:
                raise ValueError(
                    f"Milestone amounts ({total_ms:,.2f}) must equal contract value "
                    f"minus down payment ({expected:,.2f})"
                )

        contract = EngineeringContract(
            contract_id=contract_id,
            engineer=engineer,
            client=client,
            project_name=project_name,
            terms=terms,
            milestone_definitions=milestone_definitions,
        )
        self.contracts[contract_id] = contract

        tx = Transaction(
            tx_type=TxType.CONTRACT_DRAFTED,
            contract_id=contract_id,
            actor=engineer,
            metadata={
                "engineer": engineer,
                "client": client,
                "project_name": project_name,
                "total_value": terms.total_value,
                "currency": terms.currency,
                "milestone_count": len(milestone_definitions),
                "contract_hash": contract.contract_hash,
            },
        )
        tx.sign(self.get_keypair(engineer))
        self.bc.add_transaction(tx)
        return contract

    # ── Signing ───────────────────────────────────────────────────────────────

    def sign_contract(self, contract_id: str, actor: str) -> dict:
        contract = self._get_contract(contract_id)

        if contract.status not in (
            ContractStatus.DRAFT,
            ContractStatus.PENDING_CLIENT_SIGNATURE,
            ContractStatus.PENDING_ENGINEER_SIGNATURE,
        ):
            raise ValueError(f"Cannot sign a contract in '{contract.status}' status")

        if actor == contract.engineer:
            role = "engineer"
        elif actor == contract.client:
            role = "client"
        else:
            raise ValueError("Only the named engineer or client may sign this contract")

        # Reject re-signing the same version
        if role in contract.signatures:
            if contract.signatures[role].contract_hash == contract.contract_hash:
                raise ValueError(f"{role.capitalize()} has already signed this version")

        kp = self.get_keypair(actor)
        sig_str = kp.sign(contract.contract_hash.encode())

        contract.signatures[role] = ContractSignature(
            actor=actor,
            role=role,
            timestamp=time.time(),
            signature=sig_str,
            public_key_pem=kp.public_pem,
            contract_hash=contract.contract_hash,
        )

        # Advance status
        if contract.both_signed():
            if contract.terms.down_payment_pct > 0:
                contract.status = ContractStatus.PENDING_DOWN_PAYMENT
            else:
                contract.status = ContractStatus.ACTIVE
        elif role == "engineer":
            contract.status = ContractStatus.PENDING_CLIENT_SIGNATURE
        else:
            contract.status = ContractStatus.PENDING_ENGINEER_SIGNATURE

        tx = Transaction(
            tx_type=TxType.CONTRACT_SIGNED,
            contract_id=contract_id,
            actor=actor,
            metadata={
                "role": role,
                "contract_hash": contract.contract_hash,
                "new_status": contract.status,
                "both_signed": contract.both_signed(),
            },
        )
        tx.sign(kp)
        self.bc.add_transaction(tx)

        return {
            "role": role,
            "both_signed": contract.both_signed(),
            "status": contract.status,
            "next_step": contract.next_step(),
        }

    def counter_propose(self, contract_id: str, actor: str,
                        new_terms: ContractTerms,
                        new_milestones: List[MilestoneDefinition],
                        notes: str = "") -> dict:
        contract = self._get_contract(contract_id)

        if actor not in (contract.engineer, contract.client):
            raise ValueError("Only contract parties may counter-propose")
        if contract.status == ContractStatus.ACTIVE:
            raise ValueError("Contract is active — use change orders instead")
        if contract.status in (ContractStatus.COMPLETED, ContractStatus.TERMINATED):
            raise ValueError(f"Cannot amend a {contract.status} contract")

        old_hash = contract.contract_hash
        contract.amendment_history.append({
            "proposed_by": actor,
            "timestamp": time.time(),
            "old_hash": old_hash,
            "notes": notes,
            "revision": len(contract.amendment_history) + 1,
        })

        # Replace terms and milestones
        contract.terms = new_terms
        contract.milestone_definitions = new_milestones
        sorted_defs = sorted(new_milestones, key=lambda m: m.order)
        contract.milestone_order = [m.id for m in sorted_defs]
        contract.milestones = {}
        for defn in sorted_defs:
            eff_rev = (defn.max_revisions if defn.max_revisions >= 0
                       else new_terms.max_revisions_per_milestone)
            contract.milestones[defn.id] = MilestoneRecord(
                stage=defn.id, name=defn.name,
                payment_amount=defn.payment_amount, max_revisions=eff_rev,
            )

        contract.contract_hash = contract._compute_hash()
        contract.signatures = {}  # both must re-sign the new version

        role = "engineer" if actor == contract.engineer else "client"
        contract.status = (ContractStatus.PENDING_CLIENT_SIGNATURE if role == "engineer"
                           else ContractStatus.PENDING_ENGINEER_SIGNATURE)

        # Proposer auto-signs their counter-proposal
        kp = self.get_keypair(actor)
        contract.signatures[role] = ContractSignature(
            actor=actor, role=role, timestamp=time.time(),
            signature=kp.sign(contract.contract_hash.encode()),
            public_key_pem=kp.public_pem, contract_hash=contract.contract_hash,
        )

        tx = Transaction(
            tx_type=TxType.CONTRACT_COUNTERED,
            contract_id=contract_id,
            actor=actor,
            metadata={"new_hash": contract.contract_hash, "old_hash": old_hash, "notes": notes},
        )
        tx.sign(kp)
        self.bc.add_transaction(tx)

        return {
            "new_contract_hash": contract.contract_hash,
            "status": contract.status,
            "revision": len(contract.amendment_history),
            "next_step": contract.next_step(),
        }

    # ── Down Payment ──────────────────────────────────────────────────────────

    def record_down_payment(self, contract_id: str, tx_id: str) -> dict:
        contract = self._get_contract(contract_id)
        if contract.status != ContractStatus.PENDING_DOWN_PAYMENT:
            raise ValueError(f"Contract is not awaiting down payment (status: {contract.status})")

        contract.down_payment_paid = True
        contract.down_payment_tx = tx_id
        contract.status = ContractStatus.ACTIVE

        # The payment layer (PaymentSmartContract._record_payment_transaction) already
        # recorded a DOWN_PAYMENT_MADE blockchain tx.  Adding another here would produce
        # a duplicate block, so we only add the CONTRACT_ACTIVATED status-change tx.
        tx = Transaction(
            tx_type=TxType.CONTRACT_ACTIVATED,
            contract_id=contract_id,
            actor=contract.client,
            metadata={
                "amount": contract.down_payment_amount(),
                "currency": contract.terms.currency,
                "payment_tx_id": tx_id,
                "new_status": ContractStatus.ACTIVE,
            },
        )
        tx.sign(self.get_keypair(contract.client))
        self.bc.add_transaction(tx)
        return {"status": contract.status, "message": "Contract activated — work may now commence"}

    # ── Deliverable Workflow ──────────────────────────────────────────────────

    def submit_deliverable(self, contract_id: str, engineer: str,
                           milestone_id: str, file_data: bytes, filename: str) -> dict:
        contract = self._get_active(contract_id)

        if engineer != contract.engineer:
            raise ValueError("Only the contract engineer may submit deliverables")
        if milestone_id not in contract.milestones:
            raise ValueError(f"Unknown milestone: {milestone_id}")

        # Sequential enforcement
        idx = contract.milestone_order.index(milestone_id)
        if idx > 0:
            prev_id = contract.milestone_order[idx - 1]
            prev_rec = contract.milestones[prev_id]
            if prev_rec.decision != ReviewDecision.APPROVED:
                raise ValueError(
                    f"'{contract.milestones[prev_id].name}' must be approved "
                    f"before submitting '{contract.milestones[milestone_id].name}'"
                )

        rec = contract.milestones[milestone_id]

        # Track billable overage
        billable = rec.revision_count >= rec.max_revisions and rec.revision_count > 0
        overage_charge = 0.0
        if billable and contract.terms.revision_hourly_rate > 0:
            overage_charge = contract.terms.revision_hourly_rate  # flat per extra revision

        cid = ipfs.add(file_data, filename)
        ipfs.pin(cid)
        file_hash = hashlib.sha256(file_data).hexdigest()

        rec.submitted = True
        rec.submission_hash = file_hash
        rec.ipfs_cid = cid
        rec.decision = None
        rec.submitted_at = time.time()
        contract.status = ContractStatus.IN_REVIEW

        tx = Transaction(
            tx_type=TxType.DELIVERABLE_SUBMITTED,
            contract_id=contract_id,
            actor=engineer,
            milestone=milestone_id,
            file_hash=file_hash,
            ipfs_cid=cid,
            metadata={
                "filename": filename,
                "milestone_name": rec.name,
                "revision_number": rec.revision_count + 1,
                "billable_revision": billable,
                "overage_charge": overage_charge,
            },
        )
        tx.sign(self.get_keypair(engineer))
        self.bc.add_transaction(tx)

        return {
            "file_hash": file_hash,
            "ipfs_cid": cid,
            "gateway": ipfs.gateway_url(cid),
            "revision_number": rec.revision_count + 1,
            "max_revisions": rec.max_revisions,
            "billable_revision": billable,
            "overage_charge": overage_charge,
        }

    def review_deliverable(self, contract_id: str, client: str,
                           milestone_id: str, decision: str, notes: str = "") -> dict:
        contract = self._get_contract(contract_id)

        if client != contract.client:
            raise ValueError("Only the contract client may review deliverables")
        if milestone_id not in contract.milestones:
            raise ValueError(f"Unknown milestone: {milestone_id}")

        rec = contract.milestones[milestone_id]
        if not rec.submitted:
            raise ValueError("No submission to review")
        if rec.decision == ReviewDecision.APPROVED:
            raise ValueError("This milestone is already approved")

        rec.decision = decision
        rec.reviewed_at = time.time()

        if decision == ReviewDecision.APPROVED:
            contract.status = ContractStatus.ACTIVE
            invoice = self._issue_invoice(contract, milestone_id)
            rec.invoice_id = invoice.invoice_id
        else:
            rec.submitted = False
            rec.revision_count += 1
            rec.revision_notes.append(
                f"Rev {rec.revision_count} ({time.strftime('%Y-%m-%d')}): {notes}"
            )
            contract.status = ContractStatus.ACTIVE

        tx = Transaction(
            tx_type=TxType.DELIVERABLE_REVIEWED,
            contract_id=contract_id,
            actor=client,
            milestone=milestone_id,
            metadata={"decision": decision, "notes": notes},
        )
        tx.sign(self.get_keypair(client))
        self.bc.add_transaction(tx)

        result = {"decision": decision, "revision_count": rec.revision_count}
        if decision == ReviewDecision.APPROVED:
            result["invoice_id"] = rec.invoice_id
            inv = contract.invoices[rec.invoice_id]
            result["amount_due"] = rec.payment_amount
            result["due_date"] = inv.due_date
            result["payment_due_days"] = contract.terms.payment_due_days
        return result

    def submit_final_delivery(self, contract_id: str, engineer: str,
                              milestone_id: str, file_data: bytes, filename: str) -> dict:
        """Upload the unwatermarked final version after the client has paid."""
        contract = self._get_contract(contract_id)

        if engineer != contract.engineer:
            raise ValueError("Only the contract engineer may upload final deliverables")
        if milestone_id not in contract.milestones:
            raise ValueError(f"Unknown milestone: {milestone_id}")

        rec = contract.milestones[milestone_id]
        if rec.decision != ReviewDecision.APPROVED:
            raise ValueError("Milestone must be approved before uploading the final version")
        if not rec.paid:
            raise ValueError("Payment must be released before the final version can be uploaded")
        if rec.final_cid:
            raise ValueError("Final version has already been uploaded for this milestone")

        cid = ipfs.add(file_data, filename)
        ipfs.pin(cid)
        file_hash = hashlib.sha256(file_data).hexdigest()

        rec.final_cid = cid
        rec.final_filename = filename
        rec.final_uploaded_at = time.time()
        rec.full_access = True

        tx = Transaction(
            tx_type=TxType.FINAL_DELIVERY_UPLOADED,
            contract_id=contract_id,
            actor=engineer,
            milestone=milestone_id,
            file_hash=file_hash,
            ipfs_cid=cid,
            metadata={"filename": filename, "milestone_name": rec.name},
        )
        tx.sign(self.get_keypair(engineer))
        self.bc.add_transaction(tx)

        return {
            "final_cid": cid,
            "final_filename": filename,
            "gateway": ipfs.gateway_url(cid),
            "file_hash": file_hash,
        }

    def _issue_invoice(self, contract: "EngineeringContract", milestone_id: str) -> Invoice:
        rec = contract.milestones[milestone_id]
        invoice_id = f"INV-{contract.contract_id}-{milestone_id.replace('%','pct')}-{int(time.time())}"
        now = time.time()
        due = now + contract.terms.payment_due_days * 86400

        inv = Invoice(
            invoice_id=invoice_id,
            contract_id=contract.contract_id,
            milestone_id=milestone_id,
            milestone_name=rec.name,
            amount=rec.payment_amount,
            currency=contract.terms.currency,
            issued_at=now,
            due_date=due,
        )
        contract.invoices[invoice_id] = inv

        tx = Transaction(
            tx_type=TxType.INVOICE_ISSUED,
            contract_id=contract.contract_id,
            actor=contract.engineer,
            milestone=milestone_id,
            metadata={"invoice_id": invoice_id, "amount": rec.payment_amount, "due_date": due},
        )
        tx.sign(self.get_keypair(contract.engineer))
        # Queue without mining — caller (review_deliverable) will mine both together
        self.bc.add_transaction(tx, mine=False)
        return inv

    def calculate_late_fees(self, contract_id: str, invoice_id: str) -> float:
        contract = self._get_contract(contract_id)
        inv = contract.invoices.get(invoice_id)
        if not inv or inv.status == InvoiceStatus.PAID:
            return 0.0
        now = time.time()
        if now <= inv.due_date:
            return 0.0
        days_late = (now - inv.due_date) / 86400
        fee = round(inv.amount * contract.terms.late_payment_penalty_daily_pct * days_late, 2)
        inv.late_fees_accrued = fee
        if inv.status != InvoiceStatus.OVERDUE:
            inv.status = InvoiceStatus.OVERDUE
            tx = Transaction(
                tx_type=TxType.LATE_FEE_APPLIED,
                contract_id=contract_id,
                actor="system",
                milestone=inv.milestone_id,
                metadata={"invoice_id": invoice_id, "late_fee": fee, "days_late": round(days_late, 1)},
            )
            tx.sign(self.get_keypair("system"))
            self.bc.add_transaction(tx)
        return fee

    # ── Legacy payment (backward compat + escrow-less path) ──────────────────

    def confirm_payment(self, contract_id: str, client: str,
                        milestone_id: str, amount: float) -> dict:
        contract = self._get_contract(contract_id)
        if contract.status == ContractStatus.TERMINATED:
            raise ValueError("Contract is terminated")

        rec = contract.milestones.get(milestone_id)
        if not rec:
            raise ValueError(f"Unknown milestone: {milestone_id}")
        if rec.decision != ReviewDecision.APPROVED:
            raise ValueError("Milestone not approved — payment blocked")
        if rec.paid:
            raise ValueError("Already paid")

        rec.paid = True
        rec.full_access = True
        rec.paid_at = time.time()

        if rec.invoice_id and rec.invoice_id in contract.invoices:
            inv = contract.invoices[rec.invoice_id]
            inv.paid_at = rec.paid_at
            inv.status = InvoiceStatus.PAID

        if all(r.paid for r in contract.milestones.values()):
            contract.status = ContractStatus.COMPLETED

        tx = Transaction(
            tx_type=TxType.PAYMENT_CONFIRMED,
            contract_id=contract_id,
            actor=client,
            milestone=milestone_id,
            metadata={"amount": amount},
        )
        tx.sign(self.get_keypair(client))
        self.bc.add_transaction(tx)
        return {
            "full_access": True,
            "ipfs_cid": rec.ipfs_cid,
            "gateway": ipfs.gateway_url(rec.ipfs_cid) if rec.ipfs_cid else None,
        }

    # ── Change Orders ─────────────────────────────────────────────────────────

    def propose_change_order(self, contract_id: str, proposer: str,
                             description: str, additional_amount: float,
                             additional_days: int,
                             affected_milestone: Optional[str] = None) -> ChangeOrder:
        contract = self._get_active(contract_id)
        if proposer not in (contract.engineer, contract.client):
            raise ValueError("Only contract parties may propose change orders")

        role = "engineer" if proposer == contract.engineer else "client"
        order_id = f"CO-{contract_id}-{len(contract.change_orders) + 1:03d}"

        co = ChangeOrder(
            order_id=order_id,
            proposed_by=proposer,
            proposed_by_role=role,
            description=description,
            additional_amount=additional_amount,
            additional_days=additional_days,
            affected_milestone=affected_milestone,
        )
        contract.change_orders[order_id] = co

        tx = Transaction(
            tx_type=TxType.CHANGE_ORDER_PROPOSED,
            contract_id=contract_id,
            actor=proposer,
            metadata={
                "order_id": order_id,
                "amount": additional_amount,
                "days": additional_days,
                "description": description,
            },
        )
        tx.sign(self.get_keypair(proposer))
        self.bc.add_transaction(tx)
        return co

    def respond_to_change_order(self, contract_id: str, responder: str,
                                order_id: str, decision: str, notes: str = "") -> ChangeOrder:
        contract = self._get_contract(contract_id)
        co = contract.change_orders.get(order_id)
        if not co:
            raise KeyError(f"Change order {order_id} not found")
        if co.status != ChangeOrderStatus.PENDING:
            raise ValueError(f"Change order is already {co.status}")
        if responder == co.proposed_by:
            raise ValueError("Cannot respond to your own change order")
        if responder not in (contract.engineer, contract.client):
            raise ValueError("Only contract parties may respond")

        co.status = ChangeOrderStatus.ACCEPTED if decision == "accept" else ChangeOrderStatus.REJECTED
        co.decided_at = time.time()
        co.decided_by = responder
        co.notes = notes

        if co.status == ChangeOrderStatus.ACCEPTED:
            contract.terms.total_value += co.additional_amount
            if co.affected_milestone and co.affected_milestone in contract.milestones:
                contract.milestones[co.affected_milestone].payment_amount += co.additional_amount

        tx = Transaction(
            tx_type=TxType.CHANGE_ORDER_DECIDED,
            contract_id=contract_id,
            actor=responder,
            metadata={"order_id": order_id, "decision": co.status, "notes": notes},
        )
        tx.sign(self.get_keypair(responder))
        self.bc.add_transaction(tx)
        return co

    def withdraw_change_order(self, contract_id: str, actor: str, order_id: str) -> ChangeOrder:
        contract = self._get_contract(contract_id)
        co = contract.change_orders.get(order_id)
        if not co:
            raise KeyError(f"Change order {order_id} not found")
        if co.proposed_by != actor:
            raise ValueError("Only the proposer may withdraw a change order")
        if co.status != ChangeOrderStatus.PENDING:
            raise ValueError(f"Cannot withdraw a {co.status} change order")
        co.status = ChangeOrderStatus.WITHDRAWN
        co.decided_at = time.time()
        return co

    # ── Termination ───────────────────────────────────────────────────────────

    def terminate_contract(self, contract_id: str, actor: str, reason: str = "") -> dict:
        contract = self._get_contract(contract_id)
        if actor not in (contract.engineer, contract.client):
            raise ValueError("Only contract parties may terminate")
        if contract.status == ContractStatus.TERMINATED:
            raise ValueError("Already terminated")

        remaining = sum(r.payment_amount for r in contract.milestones.values() if not r.paid)
        termination_fee = round(remaining * contract.terms.termination_fee_pct, 2)
        contract.status = ContractStatus.TERMINATED

        tx = Transaction(
            tx_type=TxType.CONTRACT_TERMINATED,
            contract_id=contract_id,
            actor=actor,
            metadata={
                "reason": reason,
                "termination_fee": termination_fee,
                "remaining_value": remaining,
            },
        )
        tx.sign(self.get_keypair(actor))
        self.bc.add_transaction(tx)
        return {
            "status": "terminated",
            "termination_fee": termination_fee,
            "message": (f"Contract terminated. Per the agreement, a termination fee of "
                        f"{contract.terms.currency} {termination_fee:,.2f} applies."),
        }

    # ── Access Control ────────────────────────────────────────────────────────

    def get_file_access(self, contract_id: str, milestone_id: str, requestor: str) -> dict:
        contract = self._get_contract(contract_id)
        rec = contract.milestones.get(milestone_id)
        if not rec:
            raise ValueError(f"Unknown milestone: {milestone_id}")
        is_engineer = requestor == contract.engineer
        if rec.full_access or is_engineer:
            return {
                "access": "full",
                "ipfs_cid": rec.ipfs_cid,
                "gateway": ipfs.gateway_url(rec.ipfs_cid) if rec.ipfs_cid else None,
            }
        if rec.submitted:
            return {"access": "preview", "ipfs_cid": None,
                    "message": "Payment required for full-resolution access"}
        return {"access": "none", "message": "No deliverable submitted yet"}

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _get_contract(self, contract_id: str) -> EngineeringContract:
        if contract_id not in self.contracts:
            raise KeyError(f"Contract {contract_id} not found")
        return self.contracts[contract_id]

    def _get_active(self, contract_id: str) -> EngineeringContract:
        contract = self._get_contract(contract_id)
        if contract.status == ContractStatus.TERMINATED:
            raise ValueError("Contract is terminated")
        if contract.status == ContractStatus.COMPLETED:
            raise ValueError("Contract is already completed")
        if contract.status in (
            ContractStatus.DRAFT,
            ContractStatus.PENDING_CLIENT_SIGNATURE,
            ContractStatus.PENDING_ENGINEER_SIGNATURE,
        ):
            raise ValueError("Contract has not been signed by both parties yet")
        if contract.status == ContractStatus.PENDING_DOWN_PAYMENT:
            raise ValueError("Down payment has not been received — contract not yet active")
        return contract
