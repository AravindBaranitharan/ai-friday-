# ReCircle AI: demo logins

One account per D1 stakeholder group. Passwords are hardcoded in `backend/app/auth.py` for the hackathon demo only. All people and data are synthetic. This is not a production identity system: there is no lockout, password reset or single sign-on. In production, sign-in would use the retailer's identity provider and role-based access control.

| Stakeholder (D1) | Name | Username | Password | Can decide | Lands on |
|---|---|---|---|---|---|
| Leadership (sponsor) | Ananya Rao | `leadership` | `Lead@2026` | Nothing (read-only) | Insights |
| Returns operations | Vikram Menon | `ops.lead` | `Ops@2026` | HC-CONDITION, HC-DISPOSITION | Review queue |
| Store teams | Meera Pillai | `store.associate` | `Store@2026` | Nothing; registers returns | Returns desk |
| Returns centres | Priya Nair | `assessor` | `Assess@2026` | HC-CONDITION | Review queue |
| Quality | Arjun Shah | `quality` | `Quality@2026` | HC-CONDITION | Review queue |
| Product safety | Sneha Kulkarni | `safety` | `Safety@2026` | HC-SAFETY | Review queue |
| Merchandising | Kavya Iyer | `merch` | `Merch@2026` | HC-DISPOSITION | Review queue |
| Customer service | Rahul Verma | `care` | `Care@2026` | HC-DISPUTE | Review queue |
| Customers | Kabir Das (CUS-00032, owns the jacket scenario order) | `customer` | `Customer@2026` | Nothing; tracks and disputes own returns | My returns |
| Suppliers / vendors | Ludhiana Outerwear Pvt Ltd | `supplier` | `Supplier@2026` | Nothing (read-only) | Cases |
| AI platform / IT | Platform Admin | `admin` | `Admin@2026` | All checkpoints; demo reset | Overview |
| Reverse-logistics partner (3PL) | Swift Reverse Logistics (3PL) | `logistics` | `Logistics@2026` | Nothing (read-only); MCP audience `3pl` | Partner insights |
| Insurer | Suraksha General Insurance | `insurer` | `Insurer@2026` | Nothing (read-only); MCP audience `insurer` | Partner insights |
| Regulator | Consumer Product Safety Desk | `regulator` | `Regulator@2026` | Nothing (read-only); MCP audience `regulator` | Partner insights |

## How sign-in is enforced

- Partner accounts (3PL, insurer, regulator) and the retailer roles (leadership, returns operations, merchandising, admin) get an MCP audience from their role. Tools outside the audience are refused with JSON-RPC error -32003. See `backend/app/partners/README.md`.

- `POST /api/auth/login` checks the username and password and returns a signed token (HMAC-SHA256, valid 8 hours).
- With a token, the approver name and role on every decision come from the token, not the form. A user who is not authorised for a checkpoint gets HTTP 403, for example "Sneha Kulkarni (Product safety) is not authorised to decide HC-DISPOSITION".
- Only store associates, returns operations, assessors, customers and admin can register returns. Only admin can reset demo data.
- Requests without a token still work, so test scripts keep running. The web app always requires sign-in.

## Suggested demo sequence

1. `store.associate`: register the "premium jacket, broken zipper" scenario and watch the agents run.
2. `safety`: open the review queue and show that the disposition task cannot be decided by product safety.
3. `merch`: approve the repair route. The stamp shows Kavya Iyer, Merchandising.
4. `customer`: open My returns and the tracking page for the same case.
5. `leadership`: open Insights.
