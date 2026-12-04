"""Read raw Zerodha equity Tradebook exports without changing portfolio lots."""
import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from io import StringIO

REQUIRED = {"symbol", "trade_date", "exchange", "segment", "trade_type",
            "quantity", "price", "trade_id", "order_id"}


def read_tradebook(content):
    if not isinstance(content, str):
        raise ValueError("Choose a Zerodha Tradebook CSV.")
    reader = csv.DictReader(StringIO(content.lstrip("\ufeff"), newline=""), strict=True)
    reader.fieldnames = [name.strip().lower() for name in (reader.fieldnames or [])]
    if not REQUIRED.issubset(reader.fieldnames) or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("Expected the Zerodha Console Equity Tradebook CSV columns.")
    result = []
    for row in reader:
        if None in row or any(value is None for value in row.values()):
            raise ValueError(f"CSV row {reader.line_num} has the wrong number of fields.")
        row = {key: value.strip() for key, value in row.items()}
        for key in ("symbol", "exchange", "segment", "trade_type"):
            row[key] = row[key].upper()
        try:
            row["trade_date"] = date.fromisoformat(row["trade_date"]).isoformat()
            for key in ("quantity", "price"):
                number = Decimal(row[key])
                if not number.is_finite() or not 0 < number < Decimal("1000000000000") or number.as_tuple().exponent < -12:
                    raise ValueError("Expected a positive price and quantity.")
                row[key] = format(number.normalize(), "f")
            if (row["segment"] != "EQ" or row["trade_type"] not in {"BUY", "SELL"}
                    or not all(row[key] for key in ("symbol", "exchange", "trade_id", "order_id"))):
                raise ValueError("Expected an equity BUY or SELL with a symbol, exchange, trade ID and order ID.")
        except (ValueError, InvalidOperation) as error:
            raise ValueError(f"Invalid trade on CSV row {reader.line_num}.") from error
        key = "|".join(row[column] for column in ("trade_date", "exchange", "segment", "trade_id"))
        result.append((key, row))
    return result
