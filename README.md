# CAFM Facility Management

Look after buildings in Odoo: requests by QR code, work orders with targets in working hours, planned maintenance, technicians on the
phone, contractors with their papers, parts from stock and costs by building. Free, LGPL-3, for Odoo 17, 18, 19 and 20, Community and
Enterprise. Published by [Scidecs](https://www.scidecs.com).

## Install

Copy `scidecs_cafm` into your addons folder, restart Odoo, update the apps list and install **CAFM Facility Management**. Inventory and
Purchase are installed with it. The user *Administrator* becomes *Facilities: Manager*. Give the roles to others in their user form.

To look around first, open **Configuration > Example Building** and load the invented site: an office tower, a housing society and shops in
India, with lifts, a DG set, HVAC, STP, WTP and fire systems. Its prices are meant as rupees. The same screen removes it.

## From the request to the cost

1. **Site, buildings, spaces, equipment.** The site holds the working hours, the time zone and the store for parts.
2. **QR labels.** Choose spaces or equipment in the list, then *Print > QR Labels*. A label opens the request page of that place.
3. **A request** comes from the page (no login), from staff in *My Requests*, from the desk or from a maintenance plan.
4. **The desk** gives it to a technician, a team or a contractor. Two targets run: when work starts and when it is done.
5. **The technician** opens *My Jobs (Phone)* or scans the label: start, checklist, photos, parts, meter, signature, done.
6. **The requester** sees the status and says whether it is fixed. *Not fixed* opens the job again.
7. **Costs** are the hours of the team, the parts used and the confirmed purchases of the work order.

## Who can do what

| | Requester | Technician | Coordinator | Manager |
|---|---|---|---|---|
| Report a problem | yes | yes | yes | yes |
| See work orders | own | own and team | all | all |
| Work, time, parts, checklist, photos | no | yes | yes | yes |
| Assign, set priority, close, cancel, plans | no | no | yes | yes |
| Buildings, equipment, contractors | no | look | yes | yes |
| Costs, targets, teams | no | no | no | yes |

## Rules the app keeps

- Targets count from the report, in the working hours and the time zone of the site, without its public holidays. A target can also count day and night.
- Each reason for waiting decides whether the clock of the completion target stops. After *Not fixed* the time in which the job was reported as done doesn't count.
- The closest target wins: site and kind of work, then site, then kind of work, then the general one.
- A plan makes no second order while the last one is open. Several missed dates make one order.
- By date and by meter: whichever comes first, and that visit counts for both. A replaced meter keeps the amount that was left.
- A contractor or crew member whose needed papers are not valid on the day of the work can't be put on a job, except by a manager. That is noted on the order.
- A contract says whether parts are charged (AMC) or included (comprehensive), and the work order shows it. It is information: costs are counted as entered.
- A stocked part leaves the stock once, with its cost of that moment. Lines of a purchase order that go into stock don't count as cost of the work order, and a part bought for the order that is not kept in stock costs only once.
- The public pages show the place, the kind of problem, times and status. No names of staff, notes, photos or costs.

## Limits to know about

- Whoever can scan a label can send a request: people without a login at most ten an hour for each code and sixty for each site. A site can be limited to people with a login.
- The pages need a connection. The labels need an address that phones can reach (`web.base.url`).
- Mails to requesters need a mail server in Odoo.
- Parts with lot or serial numbers can't be used from the work order.
- The phone page offers the parts that are in the store of the site. Other parts are added in Odoo.
- A photo and a signature are possible for every job, but the app doesn't insist on them.
- Contractors have no login. A coordinator records their work.
- The app knows no legal rules. You enter the certificates that apply to you with their expiry dates. Those in the example are made up.
- Taxes on purchase orders are the ones you set in Odoo.
- The signature is a drawing with a typed name.
- The equipment list is separate from Odoo's Maintenance app.
- No leases, rent, visitors, floor plans or sensors.

## Development

`scripts/make_series.py <17|18|19|20> <dest>` writes the module for one Odoo version. The tests use the request page and the
technician's pages with real web requests.

## Usage reporting and update alerts

The app sends nothing until an administrator allows it. After an install or upgrade from Apps, an administrator is asked once:
*Allow* or *No thanks*. Leaving the page counts as no. The answer can be changed in *Facilities > Updates & Alerts*.

If allowed, the app sends Scidecs a short report once a day and shows new versions and critical fixes on that screen. The report contains
an install ID, the Odoo address, company names and country, Odoo and app versions, user counts, record counts for this app and an alert contact if you entered one.
Never buildings, equipment, people, requests, photos, contracts or amounts. Scidecs may look up public information about your company to understand who uses its apps.
Privacy policy: https://www.scidecs.com/privacy

Each administrator gets one to-do per new version, removed after the upgrade.
