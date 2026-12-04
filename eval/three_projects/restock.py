# SPDX-License-Identifier: MIT
"""Read UTF-8 CSV (sku,on_hand,target) on stdin and emit a JSON reorder list."""

import csv
import json
import sys


def calculate(lines):
    reader = csv.reader(lines, strict=True)
    if next(reader, None) != ["sku", "on_hand", "target"]:
        raise ValueError("expected sku,on_hand,target header")
    seen, orders = set(), []
    for row in reader:
        if len(row) != 3:
            raise ValueError("expected three fields")
        sku, stock, target = row
        if not sku.strip() or sku in seen:
            raise ValueError("empty or duplicate SKU")
        seen.add(sku)
        stock, target = int(stock), int(target)
        if min(stock, target) < 0:
            raise ValueError("negative quantity")
        if stock < target:
            orders.append({"sku": sku, "order": target - stock})
    return sorted(orders, key=lambda item: item["sku"])


if __name__ == "__main__":
    try:
        print(json.dumps(calculate(sys.stdin)))
    except (ValueError, csv.Error) as error:
        print(error, file=sys.stderr)
        sys.exit(2)
