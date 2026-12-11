"""Knowledge assets in pgvector (G2).

Six asset types are held in `knowledge_assets` / `knowledge_chunks` and move through
queued -> generated -> vectorised. KA-RET-POLICY is migrated from the `policies` table;
the other five are synthetic (deterministic templates, seed 42, Indian retail context, INR,
synthetic company names). Embeddings use the same space as the rest of the app
(`app_meta.embedding_space`: local 384-dim hashed unless a live embedding model was used).
"""
from __future__ import annotations

import random
from pathlib import Path

from . import llm
from .db import execute, executemany, meta_get, pool, q, q1, vec

DDL_PATH = Path(__file__).parent / "schema_v12_data.sql"

# id -> (type, title, description)
ASSETS: dict[str, tuple[str, str, str]] = {
    "KA-RET-POLICY": ("return_policy", "Return policy handbook",
                      "Approved returns, safety and refund policy clauses (migrated from the policy register)."),
    "KA-RET-INVOICE-BANDS": ("invoice_bands", "Return invoice value bands",
                             "Credit-note, GST reversal and approval thresholds by invoice value band."),
    "KA-RET-RL-CONTRACTS": ("rl_contract", "Reverse-logistics contracts",
                            "Master services agreement with the 3PL: pickup and linehaul SLAs, rates, liability, claims."),
    "KA-RET-SHIP-INSURANCE": ("shipping_insurance", "Shipping (inland transit) insurance",
                              "Open transit policy covering outbound and reverse shipments against damage in transit."),
    "KA-RET-LOSS-INSURANCE": ("loss_insurance", "Post-return loss insurance",
                              "Stock-in-custody cover for returned goods held at stores and the returns centre."),
    "KA-VOICE-INBOX": ("voice_inbox", "Customer voice inbox",
                       "40 synthetic transcribed customer calls and emails about returns (no personal data)."),
}
TYPE_TO_ID = {t: aid for aid, (t, _, _) in ASSETS.items()}


def ensure_schema() -> None:
    with pool.connection() as conn:
        conn.execute(DDL_PATH.read_text())


# ------------------------------------------------------------------ synthetic content

INVOICE_BANDS = [
    ("Band 1: invoice value up to INR 999",
     "Band 1 covers return lines with an invoice value up to INR 999. The store or returns centre issues the credit note against the original invoice once refund eligibility is confirmed by the refund policy service. No finance approval is needed. GST is reversed on the same credit note at the original rate."),
    ("Band 2: INR 1,000 to INR 4,999",
     "Band 2 covers return lines from INR 1,000 to INR 4,999. Credit notes are raised by returns operations. Disposition follows the standard or agentic path; HC-DISPOSITION is only required when the path is non-standard or a positive-value item would be disposed of."),
    ("Band 3: INR 5,000 to INR 14,999",
     "Band 3 covers return lines from INR 5,000 to INR 14,999. Any disposition above INR 5,000 requires HC-DISPOSITION approval by returns operations or merchandising before execution. The credit note is raised only after the refund decision; the disposition decision never changes refund entitlement."),
    ("Band 4: INR 15,000 and above",
     "Band 4 covers return lines of INR 15,000 and above. In addition to HC-DISPOSITION, the regional finance controller countersigns the credit note within two working days. Items are transported in tamper-evident bags and are declared at full invoice value to the carrier and insurer."),
    ("Credit note timing",
     "Credit notes must be issued within 7 calendar days of the refund decision and in any case before the GST return for the month in which the return was accepted. Late credit notes require a finance exception reference."),
    ("Partial returns from multi-line invoices",
     "When one line of a multi-line invoice is returned, the credit note references the original invoice number and line. Bundle discounts are apportioned pro rata across lines; the refund equals the apportioned net price, not the list price."),
    ("Free gifts and promotional bundles",
     "Where a free gift was issued with a qualifying purchase, the gift must accompany the return or its declared promotional value (shown on the invoice) is deducted from the refund. The deduction is stated on the credit note."),
    ("Loyalty points and vouchers",
     "Loyalty points earned on a returned line are reversed on the credit note. Points or vouchers redeemed to pay for the line are re-credited to the customer's loyalty account, not refunded as cash."),
    ("Cash-on-delivery refunds",
     "Cash-on-delivery orders are refunded by bank transfer to an account the customer confirms through the secure refund link, or as store credit if the customer prefers. Bank details are never collected over phone or email."),
    ("Invoice matching for e-commerce returns",
     "E-commerce returns are matched to the fulfilment invoice from the Bhiwandi fulfilment centre. A mismatch between the returned SKU and the invoiced SKU places the case in awaiting evidence for the wrong-item process; no credit note is raised until the mismatch is resolved."),
]

RL_CONTRACTS = [
    ("Parties and scope (SRL-MSA-2026-04)",
     "Master services agreement SRL-MSA-2026-04 between ReCircle Retail and Swift Reverse Logistics Pvt Ltd (the 3PL) covers doorstep pickup of e-commerce returns, store-to-centre consolidation and linehaul to the Central Returns Centre Sriperumbudur (RC-CHN). Term: 1 April 2026 to 31 March 2028."),
    ("Pickup SLA",
     "The 3PL attempts doorstep pickup within 48 hours of the return request in metro cities (Mumbai, New Delhi, Bengaluru, Chennai, Hyderabad, Kolkata, Pune) and within 72 hours elsewhere. Two failed attempts are escalated to customer service; the refund decision is not delayed by a failed pickup."),
    ("Linehaul transit SLA to RC-CHN",
     "Transit time from origin to RC-CHN is 2 days from South region stores, 3 days from West region stores and the Bhiwandi e-commerce hub, and 4 days from North and East region stores. Store returns are consolidated twice weekly."),
    ("Freight rates",
     "Doorstep reverse pickup: INR 65 per parcel up to 0.5 kg plus INR 18 per additional 0.5 kg. Store consolidation: INR 1,450 per cage to RC-CHN. Rates are fixed for the first contract year and indexed to diesel price thereafter."),
    ("Battery and dangerous goods handling",
     "Items with lithium batteries (earbuds, power banks, trimmers, smartwatches) carry a dangerous-goods surcharge of INR 40 per parcel. Swollen, leaking or recalled batteries are moved by road only in fire-retardant bags and are delivered directly to the quarantine cage at RC-CHN."),
    ("Packaging and chain of custody",
     "The 3PL seals each return in a tamper-evident bag with the case ID barcode. Proof of pickup and proof of delivery are captured with timestamp and photo. A broken seal on arrival is recorded as a custody exception."),
    ("Liability for loss and damage",
     "The 3PL is liable for loss or damage in its custody up to the declared value, capped at INR 5,000 per parcel. Claims above the cap are made under the retailer's transit insurance, and the insurer may recover the capped amount from the 3PL."),
    ("Claims window",
     "Damage or shortage must be notified to the 3PL within 7 days of delivery to RC-CHN with photos of the outer packaging and the item. The 3PL settles accepted claims within 30 days by credit against the next invoice."),
    ("SLA penalties",
     "Pickup or transit SLA breaches above 5% of monthly volume incur a service credit of 5% of that month's freight. Lost parcels are credited at declared value up to the liability cap."),
    ("Data protection",
     "The 3PL receives only the pickup address, a masked phone number and the case ID. It must not retain customer data beyond 30 days after delivery and must not use it for any other purpose."),
    ("Bulk consolidation partner",
     "Dakshin Freight Lines operates weekly full-truck consolidation from RC-CHN to supplier warehouses for supplier returns and to authorised recyclers for e-waste. Rate: INR 38 per kg, minimum INR 4,500 per trip."),
    ("Reporting",
     "The 3PL provides a daily feed of pickup, in-transit and delivered events per case ID. ReCircle shares weekly aggregate volumes by stage and destination route through the partner intelligence service; no customer-level data is shared back."),
]

SHIP_INSURANCE = [
    ("Policy and insurer",
     "Open inland transit policy SGI/MOT/2026/0412 issued by Suraksha General Insurance Ltd covers outbound deliveries and reverse shipments of ReCircle Retail stock within India. Policy period: 1 April 2026 to 31 March 2027."),
    ("Basis of cover",
     "Goods are insured at invoice value. Damage in transit is indemnified at 90% of invoice value per item, less a deductible of INR 250 per claim."),
    ("Trigger for a transit-damage claim",
     "A claim arises when a return is registered with reason 'damaged in transit' or when RC-CHN records damage to an item whose tamper-evident seal was intact at pickup. The case ID and inspection photos form the claim evidence."),
    ("Claim window and documents",
     "Claims are notified within 7 days of the damage being recorded. Required documents: invoice, proof of pickup and delivery, photos of outer packaging and item, inspection grade from the case record."),
    ("Exclusions",
     "Excluded: inadequate packing by the retailer, normal wear, inherent vice, cosmetic leakage where the outer carton is undamaged, and any item already graded D before dispatch."),
    ("Batteries and electronics",
     "Battery swelling discovered after transit is covered only where the outer packaging shows impact or crush damage. Recalled batches are excluded from transit cover and handled under the recall procedure."),
    ("Recovery from carriers",
     "Suraksha General may recover up to the 3PL liability cap (INR 5,000 per parcel) from the carrier. The retailer cooperates by providing the chain-of-custody record."),
    ("Aggregate reporting",
     "Monthly bordereaux to the insurer contain aggregate counts and insured values by category and claim type only. Customer names, contacts and payment details are never shared."),
]

LOSS_INSURANCE = [
    ("Policy and scope",
     "Stock-in-custody policy SGI/SIC/2026/0977 issued by Suraksha General Insurance Ltd covers returned goods held at stores, at RC-CHN and in quarantine cages until disposition is executed."),
    ("Insured perils",
     "Covered perils: theft with forcible entry, fire, water damage, and mis-handling loss where the WMS shows the item received but it cannot be located at cycle count."),
    ("Basis of settlement",
     "Post-return loss is settled at 80% of item invoice value for items of INR 1,000 and above, less a deductible of INR 500 per claim. Items under INR 1,000 are self-insured by the retailer."),
    ("Evidence required",
     "A claim needs the case ID, the WMS receipt and last-location records, the cycle-count variance report and, for theft, a police report."),
    ("Recalled and quarantined items",
     "Recalled items in quarantine are insured at unit cost, not invoice value, because they cannot be resold."),
    ("Exclusions",
     "Items already dispositioned to recycle, items graded D, and unexplained shortages without a WMS receipt are excluded."),
    ("Claims handling",
     "Returns operations files claims monthly in arrears. The insurer settles within 45 days of complete documents."),
    ("Aggregate reporting",
     "The insurer receives aggregate exposure by category and route through the partner intelligence service: counts, insured value and estimated claimable value only."),
]

VOICE_TOPICS = [
    ("refund_timing", "Customer asks when the refund for the returned {product} will arrive. Agent explains the refund is decided by the refund policy, independently of inspection, and is usually credited within 5 to 7 working days of the decision."),
    ("pickup_missed", "Customer reports that the courier did not come for the scheduled pickup of the {product}. Agent confirms a second pickup attempt within 48 hours and notes that the return window is paused while the pickup is pending."),
    ("damaged_transit", "Customer says the {product} arrived with a crushed box and wants to return it. Agent registers the return with reason 'damaged in transit' and asks for photos of the outer packaging for the transit insurance claim."),
    ("hygiene_refusal", "Customer is unhappy that the {product} cannot be resold after the hygiene liner was removed. Agent explains the hygiene rule, confirms the refund is unaffected, and that the item will not go back on sale."),
    ("skin_reaction", "Customer reports a skin reaction after using the {product}. Agent registers the return, advises medical attention if symptoms persist, and confirms the product will be quarantined and reported to the supplier quality team."),
    ("wrong_item", "Customer received a different item from the {product} ordered. Agent opens a wrong-item return; the invoice mismatch is checked before a credit note is raised."),
    ("missing_parts", "Customer says the {product} was missing a mounting part. Agent asks whether the customer wants a replacement part or a return; the case is routed for supplier confirmation."),
    ("warranty_vs_return", "Customer wants to return the {product} after the return window because it stopped charging. Agent explains it falls under the manufacturer warranty and books a service request instead of a return."),
    ("grade_dispute", "Customer disputes the condition grade given to the returned {product} and asks for a review. Agent raises a dispute; customer service will review the evidence and respond within 3 working days."),
    ("recall", "Customer heard about a recall and asks whether the {product} is affected. Agent checks the batch number, confirms eligibility for a full refund, and explains the item must not be used and will be collected separately."),
    ("exchange", "Customer wants to exchange the {product} for a different size rather than receive a refund. Agent processes an exchange; the returned item goes through the standard path."),
    ("cod_refund", "Customer paid cash on delivery for the {product} and asks how the refund will be paid. Agent sends the secure refund link to confirm bank details (details not taken over the call)."),
]


def _voice_inbox(rng: random.Random) -> list[dict]:
    prods = q("SELECT sku, name, category, subcategory FROM products ORDER BY sku")
    recalled = {r["sku"] for r in q("SELECT sku FROM recalls")}
    stores = q("SELECT id, name FROM stores WHERE type='store' ORDER BY id")
    channels = ["Transcribed call", "Email", "Transcribed call", "Chat transcript"]
    out = []
    for i in range(40):
        topic, template = VOICE_TOPICS[i % len(VOICE_TOPICS)]
        cat_pref = {"hygiene_refusal": "apparel", "skin_reaction": "personal_care", "warranty_vs_return": "small_electronics",
                    "recall": "small_electronics", "missing_parts": "homeware"}.get(topic)
        pool_ = [p for p in prods if p["category"] == cat_pref] if cat_pref else prods
        if topic == "hygiene_refusal":
            pool_ = [p for p in prods if p["subcategory"] in ("swimwear", "innerwear")]
        elif topic == "recall":
            pool_ = [p for p in prods if p["sku"] in recalled] or pool_
        p = rng.choice(pool_)
        s = rng.choice(stores)
        ch = rng.choice(channels)
        day = 1 + rng.randrange(28)
        mins, secs = rng.randint(2, 11), rng.randint(0, 59)
        sentiment = rng.choice(["neutral", "frustrated", "satisfied", "anxious"])
        head = f"{ch}, {day:02d} Nov 2026" + (f", {mins}m{secs:02d}s" if ch != "Email" else "")
        body = template.format(product=p["name"])
        text = (f"[{head}] Topic: {topic.replace('_', ' ')}. Store or channel: {s['name']}. SKU {p['sku']}. "
                f"{body} Customer sentiment: {sentiment}. Personal details redacted at transcription.")
        out.append({"title": f"VOC-{i + 1:03d} {topic.replace('_', ' ')}", "text": text, "category": p["category"], "ref": f"VOC-{i + 1:03d}"})
    return out


def _generate(asset_id: str) -> list[dict]:
    """Return chunk dicts (title, text, category, ref) for an asset."""
    if asset_id == "KA-RET-POLICY":
        return [{"title": r["title"], "text": r["text"], "category": r["category"], "ref": r["id"], "version": r["version"]}
                for r in q("SELECT id, category, title, text, version FROM policies ORDER BY id")]
    if asset_id == "KA-VOICE-INBOX":
        return _voice_inbox(random.Random(42))
    src = {"KA-RET-INVOICE-BANDS": ("INV", INVOICE_BANDS), "KA-RET-RL-CONTRACTS": ("RLC", RL_CONTRACTS),
           "KA-RET-SHIP-INSURANCE": ("SHI", SHIP_INSURANCE), "KA-RET-LOSS-INSURANCE": ("LOS", LOSS_INSURANCE)}[asset_id]
    return [{"title": t, "text": x, "category": "general", "ref": f"{src[0]}-{i + 1:03d}"} for i, (t, x) in enumerate(src[1])]


def _space() -> str:
    return meta_get("embedding_space", "hashed") or "hashed"


def _embed(texts: list[str]) -> list[list[float]]:
    vecs, _ = llm.embed(texts, prefer="hashed" if _space() == "hashed" else None)
    return vecs


def queue(asset_id: str) -> None:
    t, title, desc = ASSETS[asset_id]
    source = "policies table (migrated)" if asset_id == "KA-RET-POLICY" else "synthetic generator v1 (seed 42)"
    version = (q1("SELECT max(version) AS v FROM policies") or {}).get("v") or "v1.0" if asset_id == "KA-RET-POLICY" else "v1.0"
    execute("""INSERT INTO knowledge_assets (id, type, title, version, status, source, description)
               VALUES (%s,%s,%s,%s,'queued',%s,%s)
               ON CONFLICT (id) DO UPDATE SET type=EXCLUDED.type, title=EXCLUDED.title, version=EXCLUDED.version,
                 source=EXCLUDED.source, description=EXCLUDED.description""", (asset_id, t, title, version, source, desc))


def generate(asset_id: str) -> int:
    chunks = _generate(asset_id)
    execute("DELETE FROM knowledge_chunks WHERE asset_id=%s", (asset_id,))
    executemany("INSERT INTO knowledge_chunks (id, asset_id, seq, text, ref, title, category) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                [(f"{asset_id}-{i + 1:03d}", asset_id, i + 1, c["text"], c["ref"], c["title"], c["category"]) for i, c in enumerate(chunks)])
    execute("UPDATE knowledge_assets SET status='generated', generated_at=now(), chunk_count=%s, vectorised_at=NULL WHERE id=%s",
            (len(chunks), asset_id))
    return len(chunks)


def vectorise(asset_id: str) -> dict | None:
    rows = q("SELECT id, title, text FROM knowledge_chunks WHERE asset_id=%s ORDER BY seq", (asset_id,))
    if not q1("SELECT 1 AS x FROM knowledge_assets WHERE id=%s", (asset_id,)):
        return None
    if rows:
        vecs = _embed([f"{r['title']}. {r['text']}" for r in rows])
        executemany("UPDATE knowledge_chunks SET embedding=%s::vector WHERE id=%s", [(vec(v), r["id"]) for r, v in zip(rows, vecs)])
    execute("UPDATE knowledge_assets SET status='vectorised', vectorised_at=now(), chunk_count=%s, embedding_space=%s WHERE id=%s",
            (len(rows), _space(), asset_id))
    return get_asset(asset_id, with_chunks=False)


def build_all(force: bool = False) -> list[dict]:
    """Queue, generate and vectorise every asset. Idempotent: skips vectorised assets unless force."""
    ensure_schema()
    for aid in ASSETS:
        row = q1("SELECT status FROM knowledge_assets WHERE id=%s", (aid,))
        if row and row["status"] == "vectorised" and not force:
            continue
        queue(aid)
        generate(aid)
        vectorise(aid)
    return list_assets()


# ------------------------------------------------------------------ read / search

def list_assets() -> list[dict]:
    return q("""SELECT a.id, a.type, a.title, a.description, a.version, a.status, a.source, a.chunk_count,
                       (SELECT count(*)::int FROM knowledge_chunks c WHERE c.asset_id=a.id AND c.embedding IS NOT NULL) AS vectorised_chunks,
                       a.embedding_space, a.created_at, a.generated_at, a.vectorised_at
                FROM knowledge_assets a ORDER BY array_position(%s::text[], a.id), a.id""", (list(ASSETS),))


def get_asset(asset_id: str, with_chunks: bool = True) -> dict | None:
    a = next((r for r in list_assets() if r["id"] == asset_id), None)
    if a and with_chunks:
        a["chunks"] = q("""SELECT id, seq, ref, title, category, text, batch_id, embedding IS NOT NULL AS vectorised
                           FROM knowledge_chunks WHERE asset_id=%s ORDER BY seq""", (asset_id,))
    return a


def _asset_ids(types: list[str] | None) -> list[str] | None:
    if not types:
        return None
    ids = [TYPE_TO_ID.get(t, t) for t in types]
    return [i for i in ids if i in ASSETS] or ["__none__"]


def available() -> bool:
    try:
        return bool(q1("SELECT 1 AS x FROM knowledge_chunks WHERE embedding IS NOT NULL LIMIT 1"))
    except Exception:  # noqa: BLE001 - tables not created yet
        return False


# Authority weighting for the policy assistant: approved policy first, customer transcripts last.
AUTHORITY = {"return_policy": 0.05, "voice_inbox": -0.05}


def search(question: str, category: str | None = None, asset_types: list[str] | None = None, k: int = 8,
           weighted: bool = True) -> list[dict]:
    [v], _ = llm.embed([question], prefer="hashed" if _space() == "hashed" else None)
    ids = _asset_ids(asset_types)
    rows = q("""SELECT c.id AS chunk_id, coalesce(c.ref, c.id) AS id, c.asset_id, a.type AS asset_type, c.seq, c.title, c.text,
                       c.category, a.version, 1 - (c.embedding <=> %s::vector) AS score
                FROM knowledge_chunks c JOIN knowledge_assets a ON a.id=c.asset_id
                WHERE c.embedding IS NOT NULL
                  AND (%s::text[] IS NULL OR c.asset_id = ANY(%s::text[]))
                  AND (%s::text IS NULL OR c.category IN (%s, 'general'))
                ORDER BY c.embedding <=> %s::vector LIMIT %s""",
             (vec(v), ids, ids, category, category, vec(v), k * 3))
    for r in rows:
        r["score"] = round(float(r["score"]) + (0.1 if category and r["category"] == category else 0.0)
                           + (AUTHORITY.get(r["asset_type"], 0.0) if weighted else 0.0), 3)
    rows.sort(key=lambda r: -r["score"])
    return rows[:k]
