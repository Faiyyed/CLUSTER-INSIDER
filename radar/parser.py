from lxml import etree


def _text(node, path):
    """Return the stripped text at `path` under `node`, or None if missing/empty."""
    if node is None:
        return None
    value = node.findtext(path)
    if value is None:
        return None
    value = value.strip()
    return value or None


def _flag(node, path):
    """Form 4 booleans are written as '1'/'0' or 'true'/'false'."""
    return (_text(node, path) or "").lower() in ("1", "true")


def parse_form4(xml_bytes, accession_no):
    """Turn one Form 4 XML document into a list of transaction dicts."""
    parser = etree.XMLParser(recover=True)
    root = etree.fromstring(xml_bytes, parser=parser)
    if root is None:
        return []

    issuer_cik = _text(root, "issuer/issuerCik")
    ticker = (_text(root, "issuer/issuerTradingSymbol") or "").upper() or None
    company = _text(root, "issuer/issuerName")
    is_10b5_1 = _flag(root, "aff10b5One")

    # A filing can list several reporting owners; we use the first one for now.
    owner = root.find("reportingOwner")
    if owner is None:
        return []
    rel = owner.find("reportingOwnerRelationship")

    rows = []
    for tx in root.findall("nonDerivativeTable/nonDerivativeTransaction"):
        rows.append({
            "accession_no": accession_no,
            "issuer_cik": issuer_cik,
            "ticker": ticker,
            "company_name": company,
            "insider_cik": _text(owner, "reportingOwnerId/rptOwnerCik"),
            "insider_name": _text(owner, "reportingOwnerId/rptOwnerName"),
            "is_officer": _flag(rel, "isOfficer"),
            "is_director": _flag(rel, "isDirector"),
            "officer_title": _text(rel, "officerTitle"),
            "trans_date": _text(tx, "transactionDate/value"),
            "trans_code": _text(tx, "transactionCoding/transactionCode"),
            "shares": _text(tx, "transactionAmounts/transactionShares/value"),
            "price": _text(tx, "transactionAmounts/transactionPricePerShare/value"),
            "shares_after": _text(tx, "postTransactionAmounts/sharesOwnedFollowingTransaction/value"),
            "is_10b5_1": is_10b5_1,
        })
    return rows



def issuer_cik_of(xml_bytes):
    """Just the issuer (company) CIK of a Form 4, even if it has no trades."""
    root = etree.fromstring(xml_bytes, parser=etree.XMLParser(recover=True))
    return _text(root, "issuer/issuerCik") if root is not None else None

