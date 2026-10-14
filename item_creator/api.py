"""What other apps may call.

An app that creates Items itself (a sales app with its own "new product" dialog, an importer)
asks here for the item code. Its items then carry codes of the same shape as the ones made on the
Item Creator page, and draw their serial numbers from the same counters.
"""

import frappe
from frappe import _
from frappe.utils import escape_html

CODE_TYPES = ("Numerical", "Character")
# Code Type -> the master's code fields, the wanted one first.
COMPANY_CODES = {"Numerical": ("company_num_code", "company_code"), "Character": ("company_code", "company_num_code")}
CATEGORY_CODES = {"Numerical": ("category_num_code", "category_code"), "Character": ("category_code", "category_num_code")}


def _master_code(doctype, name, fields):
	"""The first of these code fields the master has filled in, or ''."""
	values = (frappe.db.get_value(doctype, name, list(fields), as_dict=True) if name else None) or {}
	return next((str(values[f]).strip() for f in fields if str(values.get(f) or "").strip()), "")


def next_item_code(company, item_group, code_type="Numerical"):
	"""The next regular item code for this company and Item Group: company code, category code, serial.

	The serial comes from the same TS Code Counter row the Item Creator page uses, and that row is
	moved on here, inside the CALLER'S transaction:

	- when the caller's work is rolled back (its Item was refused), the number is free again, so a
	  failed attempt leaves no gap;
	- the row stays locked until the caller commits, so two callers never receive the same code.

	Call it as late as possible, in the request that inserts the Item, and do not commit in between.

	Two callers at the same moment: the second waits for the first. Where the database then refuses
	a counter row that changed after the second caller's request began (innodb_snapshot_isolation,
	which MariaDB 11.8 runs with; error 1020), this raises frappe.QueryDeadlockError. Nothing is
	lost and no code is given twice; catch it to tell the person to try again.

	`code_type` says which of a master's two codes is wanted, as the Code Type toggle does on the
	page: "Numerical" (01) or "Character" (ABC). A master that has only the other one gives that
	one, so a site that filled in a single code per master still gets a code.

	Not whitelisted and not role-checked: the caller decides who may create an Item.
	"""
	if code_type not in CODE_TYPES:
		frappe.throw(_("Code Type must be one of: {0}.").format(", ".join(CODE_TYPES)))

	doc = frappe.new_doc("TS Item Creator")
	doc.creation_type = "Regular Item"
	doc.has_variant = 0
	doc.company = company
	doc.item_group = item_group
	doc.company_code_type = doc.category_code_type = code_type
	doc.company_code = _master_code("Company", company, COMPANY_CODES[code_type])
	doc.category_code = _master_code("Item Group", item_group, CATEGORY_CODES[code_type])

	if not doc.company_code:
		frappe.throw(
			_(
				"Company <b>{0}</b> has no code for item codes.<br>"
				"Open the Company, fill in <b>Company Code (123)</b> or <b>Company Code (ABC)</b>, then try again."
			).format(escape_html(company or "")),
			title=_("Company Code Missing"),
		)
	if not doc.category_code:
		frappe.throw(
			_(
				"Item Group <b>{0}</b> has no code for item codes.<br>"
				"Open the Item Group, fill in <b>Category Code (123)</b> or <b>Category Code (ABC)</b>, then try again."
			).format(escape_html(item_group or "")),
			title=_("Category Code Missing"),
		)

	# The document is never saved: it only lends its numbering, so the page and this function
	# cannot drift apart.
	doc._assign_serial()
	doc._build_item_code()
	return doc.generated_item_code
