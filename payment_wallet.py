# payment_wallet.py
import hashlib
import json
import time
import base64
import secrets
from dataclasses import dataclass, field
from typing import Dict, Optional, List, Any
from enum import Enum
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.backends import default_backend
from cryptography.exceptions import InvalidSignature
from blockchain import Transaction, TxType


# ─── Enums ────────────────────────────────────────────────────────────────────

class WalletType(str, Enum):
    ENGINEER = "engineer"
    CLIENT   = "client"
    ESCROW   = "escrow"

class PaymentStatus(str, Enum):
    PENDING    = "pending"
    IN_ESCROW  = "in_escrow"
    RELEASED   = "released"
    REFUNDED   = "refunded"
    DISPUTED   = "disputed"


# ─── Dataclasses ──────────────────────────────────────────────────────────────

@dataclass
class Wallet:
    address: str
    owner: str
    wallet_type: WalletType
    balance: float = 0.0
    locked_balance: float = 0.0
    created_at: float = field(default_factory=time.time)
    private_key: Optional[str] = None

    def available(self) -> float:
        return round(self.balance - self.locked_balance, 2)

    def to_dict(self) -> dict:
        return {
            "address": self.address,
            "owner": self.owner,
            "type": self.wallet_type.value,
            "balance": self.balance,
            "locked_balance": self.locked_balance,
            "available": self.available(),
            "created_at": self.created_at,
        }


@dataclass
class PaymentTransaction:
    tx_id: str
    from_address: str
    to_address: str
    amount: float
    contract_id: str
    milestone: str
    status: PaymentStatus
    label: str = ""                   # human-readable label
    created_at: float = field(default_factory=time.time)
    released_at: Optional[float] = None
    signature: Optional[str] = None
    tx_hash: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "tx_id": self.tx_id,
            "from": self.from_address,
            "to": self.to_address,
            "amount": self.amount,
            "contract_id": self.contract_id,
            "milestone": self.milestone,
            "label": self.label,
            "status": self.status.value,
            "created_at": self.created_at,
            "released_at": self.released_at,
            "tx_hash": self.tx_hash,
        }


# ─── Payment Smart Contract ───────────────────────────────────────────────────

class PaymentSmartContract:
    """
    Escrow-based milestone payment engine with down payment support.
    """

    def __init__(self, blockchain_engine):
        self.engine = blockchain_engine
        self.wallets: Dict[str, Wallet] = {}
        self.payments: Dict[str, PaymentTransaction] = {}
        self.disputes: Dict[str, dict] = {}

    # ── Wallet management ─────────────────────────────────────────────────────

    def create_wallet(self, owner: str, wallet_type: WalletType) -> Wallet:
        existing = [w for w in self.wallets.values()
                    if w.owner == owner and w.wallet_type == wallet_type]
        if existing:
            raise ValueError(f"{owner} already has a {wallet_type.value} wallet")

        private_key = rsa.generate_private_key(
            public_exponent=65537, key_size=2048, backend=default_backend()
        )
        public_key = private_key.public_key()
        pub_bytes = public_key.public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        address = "0x" + hashlib.sha256(pub_bytes).hexdigest()[:40]
        private_pem = private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()

        wallet = Wallet(address=address, owner=owner,
                        wallet_type=wallet_type, private_key=private_pem)
        self.wallets[address] = wallet
        return wallet

    def get_wallet(self, address: str) -> Optional[Wallet]:
        return self.wallets.get(address)

    def get_user_wallets(self, owner: str) -> List[Wallet]:
        return [w for w in self.wallets.values() if w.owner == owner]

    def get_primary_wallet(self, owner: str, wallet_type: WalletType) -> Optional[Wallet]:
        for w in self.wallets.values():
            if w.owner == owner and w.wallet_type == wallet_type:
                return w
        return None

    def get_balance(self, address: str) -> dict:
        wallet = self.get_wallet(address)
        if not wallet:
            raise ValueError(f"Wallet {address} not found")
        return {
            "address": address,
            "total": wallet.balance,
            "available": wallet.available(),
            "locked": wallet.locked_balance,
        }

    # ── Down payment (released directly to engineer — non-escrow retainer) ───

    def process_down_payment(self, contract_id: str, from_address: str) -> PaymentTransaction:
        contract = self.engine.contracts.get(contract_id)
        if not contract:
            raise ValueError(f"Contract {contract_id} not found")

        amount = contract.down_payment_amount()
        from_wallet = self.get_wallet(from_address)
        if not from_wallet:
            raise ValueError(f"Wallet {from_address} not found")
        if from_wallet.available() < amount:
            raise ValueError(
                f"Insufficient funds. Available: {from_wallet.available():,.2f}, "
                f"Required: {amount:,.2f}"
            )

        eng_wallet = self._get_engineer_wallet_obj(contract_id)

        # Transfer directly (retainer is non-escrow)
        from_wallet.balance -= amount
        eng_wallet.balance += amount

        tx_id = hashlib.sha256(f"down_{contract_id}{time.time()}".encode()).hexdigest()[:16]
        payment = PaymentTransaction(
            tx_id=tx_id,
            from_address=from_address,
            to_address=eng_wallet.address,
            amount=amount,
            contract_id=contract_id,
            milestone="down_payment",
            status=PaymentStatus.RELEASED,
            label=f"Down payment / retainer — {contract.project_name}",
            released_at=time.time(),
        )
        self.payments[f"{contract_id}_down_payment"] = payment
        self._record_payment_transaction(payment, "down_payment")
        return payment

    # ── Escrow milestone payments ─────────────────────────────────────────────

    def deposit_to_escrow(self, contract_id: str, milestone: str,
                          from_address: str, amount: float) -> PaymentTransaction:
        from_wallet = self.get_wallet(from_address)
        if not from_wallet:
            raise ValueError(f"Wallet {from_address} not found")
        if from_wallet.available() < amount:
            raise ValueError(f"Insufficient funds. Available: {from_wallet.available():,.2f}")

        payment_key = f"{contract_id}_{milestone}"
        if payment_key in self.payments:
            existing = self.payments[payment_key]
            if existing.status in (PaymentStatus.IN_ESCROW, PaymentStatus.RELEASED):
                raise ValueError(f"Payment already exists for milestone '{milestone}'")

        escrow_address = self._create_escrow_wallet(contract_id, milestone)
        escrow_wallet = self.get_wallet(escrow_address)

        from_wallet.balance -= amount
        escrow_wallet.balance += amount
        escrow_wallet.locked_balance += amount

        tx_id = hashlib.sha256(f"{contract_id}{milestone}{time.time()}".encode()).hexdigest()[:16]
        payment = PaymentTransaction(
            tx_id=tx_id,
            from_address=from_address,
            to_address=escrow_address,
            amount=amount,
            contract_id=contract_id,
            milestone=milestone,
            status=PaymentStatus.IN_ESCROW,
            label=f"Escrow deposit — milestone: {milestone}",
        )
        self.payments[payment_key] = payment
        self._record_payment_transaction(payment, "deposit")
        return payment

    def release_payment(self, contract_id: str, milestone: str,
                        client_address: str, engineer_address: str) -> PaymentTransaction:
        payment_key = f"{contract_id}_{milestone}"
        payment = self.payments.get(payment_key)
        if not payment:
            raise ValueError(f"No escrow payment found for '{milestone}'")
        if payment.status != PaymentStatus.IN_ESCROW:
            raise ValueError(f"Payment is '{payment.status}', cannot release")
        if payment.from_address != client_address:
            raise ValueError("Only the depositing client can release payment")

        escrow_wallet = self.get_wallet(payment.to_address)
        engineer_wallet = self.get_wallet(engineer_address)
        if not engineer_wallet:
            raise ValueError(f"Engineer wallet {engineer_address} not found")

        escrow_wallet.balance -= payment.amount
        escrow_wallet.locked_balance -= payment.amount
        engineer_wallet.balance += payment.amount

        payment.status = PaymentStatus.RELEASED
        payment.released_at = time.time()
        payment.label = f"Payment released — milestone: {milestone}"

        self._record_payment_transaction(payment, "release")
        return payment

    def refund_payment(self, contract_id: str, milestone: str, reason: str) -> PaymentTransaction:
        payment_key = f"{contract_id}_{milestone}"
        payment = self.payments.get(payment_key)
        if not payment:
            raise ValueError(f"No escrow payment found for '{milestone}'")
        if payment.status != PaymentStatus.IN_ESCROW:
            raise ValueError(f"Payment is '{payment.status}', cannot refund")

        escrow_wallet = self.get_wallet(payment.to_address)
        client_wallet = self.get_wallet(payment.from_address)

        escrow_wallet.balance -= payment.amount
        escrow_wallet.locked_balance -= payment.amount
        client_wallet.balance += payment.amount

        payment.status = PaymentStatus.REFUNDED
        payment.label = f"Refunded — milestone: {milestone} ({reason})"

        self._record_payment_transaction(payment, "refund", {"reason": reason})
        return payment

    def dispute_payment(self, contract_id: str, milestone: str,
                        raised_by: str, reason: str) -> dict:
        payment_key = f"{contract_id}_{milestone}"
        payment = self.payments.get(payment_key)
        if not payment:
            raise ValueError(f"No escrow payment found for '{milestone}'")
        if payment.status != PaymentStatus.IN_ESCROW:
            raise ValueError(f"Payment is '{payment.status}', cannot dispute")

        payment.status = PaymentStatus.DISPUTED
        dispute = {
            "payment_id": payment_key,
            "raised_by": raised_by,
            "reason": reason,
            "raised_at": time.time(),
            "resolved": False,
        }
        self.disputes[payment_key] = dispute
        self._record_payment_transaction(payment, "dispute", {"reason": reason})
        return dispute

    def resolve_dispute(self, contract_id: str, milestone: str,
                        decision: str, resolver: str) -> PaymentTransaction:
        payment_key = f"{contract_id}_{milestone}"
        dispute = self.disputes.get(payment_key)
        if not dispute or dispute.get("resolved"):
            raise ValueError("No active dispute found")

        payment = self.payments.get(payment_key)
        escrow_wallet = self.get_wallet(payment.to_address)

        if decision == "release":
            eng_wallet = self._get_engineer_wallet_obj(contract_id)
            escrow_wallet.balance -= payment.amount
            escrow_wallet.locked_balance -= payment.amount
            eng_wallet.balance += payment.amount
            payment.status = PaymentStatus.RELEASED
        elif decision == "refund":
            client_wallet = self.get_wallet(payment.from_address)
            escrow_wallet.balance -= payment.amount
            escrow_wallet.locked_balance -= payment.amount
            client_wallet.balance += payment.amount
            payment.status = PaymentStatus.REFUNDED

        dispute.update({"resolved": True, "decision": decision,
                        "resolver": resolver, "resolved_at": time.time()})
        self._record_payment_transaction(payment, f"dispute_{decision}", {"resolver": resolver})
        return payment

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _create_escrow_wallet(self, contract_id: str, milestone: str) -> str:
        escrow_id = f"escrow_{contract_id}_{milestone}"
        address = "0x" + hashlib.sha256(escrow_id.encode()).hexdigest()[:40]
        if address not in self.wallets:
            self.wallets[address] = Wallet(
                address=address, owner=escrow_id,
                wallet_type=WalletType.ESCROW,
            )
        return address

    def _get_engineer_wallet_obj(self, contract_id: str) -> Wallet:
        contract = self.engine.contracts.get(contract_id)
        if not contract:
            raise ValueError(f"Contract {contract_id} not found")
        wallets = self.get_user_wallets(contract.engineer)
        if not wallets:
            raise ValueError(f"No wallet found for engineer {contract.engineer}")
        return wallets[0]

    def _record_payment_transaction(self, payment: PaymentTransaction,
                                    action: str, metadata: dict = None):
        _MAP = {
            "down_payment":      TxType.DOWN_PAYMENT_MADE,
            "deposit":           TxType.ESCROW_DEPOSIT,
            "release":           TxType.PAYMENT_RELEASED,
            "refund":            TxType.PAYMENT_REFUNDED,
            "dispute":           TxType.PAYMENT_DISPUTED,
            "dispute_release":   TxType.PAYMENT_RELEASED,
            "dispute_refund":    TxType.PAYMENT_REFUNDED,
        }
        tx_type = _MAP.get(action, TxType.PAYMENT_CONFIRMED)

        tx = Transaction(
            tx_type=tx_type,
            contract_id=payment.contract_id,
            actor=payment.from_address,
            milestone=payment.milestone,
            metadata={
                "action": action,
                "amount": payment.amount,
                "tx_id": payment.tx_id,
                "label": payment.label,
                "status": payment.status.value,
                **(metadata or {}),
            },
        )
        if hasattr(self.engine, "get_keypair"):
            tx.sign(self.engine.get_keypair("system"))
        self.engine.bc.add_transaction(tx)
        payment.tx_hash = tx.tx_hash

    def get_payment_history(self, contract_id: str) -> List[dict]:
        return [p.to_dict() for p in self.payments.values()
                if p.contract_id == contract_id]


# ─── Payment Processor ────────────────────────────────────────────────────────

class PaymentProcessor:
    """High-level orchestrator — integrates with SmartContractEngine."""

    def __init__(self, contract_engine, payment_contract: PaymentSmartContract):
        self.engine = contract_engine
        self.payment_contract = payment_contract

    def setup_wallets(self, engineer: str, client: str) -> dict:
        """Ensure both parties have wallets; create if missing."""
        eng_w = self.payment_contract.get_primary_wallet(engineer, WalletType.ENGINEER)
        cli_w = self.payment_contract.get_primary_wallet(client, WalletType.CLIENT)

        if not eng_w:
            eng_w = self.payment_contract.create_wallet(engineer, WalletType.ENGINEER)
        if not cli_w:
            cli_w = self.payment_contract.create_wallet(client, WalletType.CLIENT)

        return {"engineer_wallet": eng_w.to_dict(), "client_wallet": cli_w.to_dict()}

    def pay_down_payment(self, contract_id: str, client_address: str) -> dict:
        contract = self.engine.contracts.get(contract_id)
        if not contract:
            raise ValueError(f"Contract {contract_id} not found")

        payment = self.payment_contract.process_down_payment(contract_id, client_address)
        result = self.engine.record_down_payment(contract_id, payment.tx_id)

        return {
            "success": True,
            "transaction": payment.to_dict(),
            "message": result["message"],
            "contract_status": result["status"],
        }

    def deposit_milestone_payment(self, contract_id: str, milestone: str,
                                   client_address: str, amount: float) -> dict:
        contract = self.engine._get_contract(contract_id)
        if milestone not in contract.milestones:
            raise ValueError(f"Invalid milestone: {milestone}")

        payment = self.payment_contract.deposit_to_escrow(
            contract_id, milestone, client_address, amount
        )
        return {
            "success": True,
            "transaction": payment.to_dict(),
            "message": f"{contract.terms.currency} {amount:,.2f} deposited into escrow for '{milestone}'",
        }

    def release_milestone_payment(self, contract_id: str, milestone: str,
                                   client_address: str, engineer_address: str) -> dict:
        contract = self.engine.contracts[contract_id]
        rec = contract.milestones[milestone]

        if rec.decision != "approved":
            raise ValueError(f"Milestone '{milestone}' is not approved yet")

        payment = self.payment_contract.release_payment(
            contract_id, milestone, client_address, engineer_address
        )

        # Mark milestone paid
        rec.paid = True
        rec.full_access = True
        rec.paid_at = time.time()

        if rec.invoice_id and rec.invoice_id in contract.invoices:
            from blockchain import InvoiceStatus
            inv = contract.invoices[rec.invoice_id]
            inv.paid_at = rec.paid_at
            inv.status = InvoiceStatus.PAID

        if all(r.paid for r in contract.milestones.values()):
            from blockchain import ContractStatus
            contract.status = ContractStatus.COMPLETED

        return {
            "success": True,
            "transaction": payment.to_dict(),
            "message": f"{contract.terms.currency} {payment.amount:,.2f} released to engineer",
        }

    def get_payment_status(self, contract_id: str, milestone: str) -> dict:
        payment_key = f"{contract_id}_{milestone}"
        payment = self.payment_contract.payments.get(payment_key)
        if not payment:
            return {"status": "not_deposited",
                    "message": "No payment deposited for this milestone"}
        return {
            "status": payment.status.value,
            "amount": payment.amount,
            "from": payment.from_address,
            "created_at": payment.created_at,
            "released_at": payment.released_at,
            "tx_hash": payment.tx_hash,
        }
