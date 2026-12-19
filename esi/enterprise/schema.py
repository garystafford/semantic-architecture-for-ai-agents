from datetime import date

AS_OF = date(2025, 12, 31)
# Fields differ by system, including what each directory calls the local customer ID.
PARTIES = {
    "customers": (
        "cif",
        "display_name",
        "domicile",
        "company_no",
        "tax_no",
        "postal_code",
        "formed_on",
        "town",
        "updated_on",
    ),
    "borrowers": (
        "borrower_id",
        "obligor_name",
        "country",
        "registry_no",
        "fiscal_code",
        "postcode",
        "established",
        "city",
        "reviewed",
    ),
    "counterparties": (
        "cp_id",
        "short_name",
        "jurisdiction",
        "incorp_ref",
        "tax_ref",
        "zip_code",
        "incorporated",
        "locality",
        "as_of",
    ),
    "subjects": (
        "subject_id",
        "rated_name",
        "registration_country",
        "registration",
        "tax_id",
        "post_code",
        "inception",
        "city",
        "observed",
    ),
}
