"""Product registry. To add a product: write a ProductModule subclass and list it here."""

from __future__ import annotations

from pathlib import Path

from app.core.product import ProductModule
from app.products.credit_card import CreditCardModule
from app.products.health_insurance import HealthInsuranceModule
from app.products.personal_loan import PersonalLoanModule
from app.products.term_life import TermLifeModule

PRODUCT_CLASSES: list[type[ProductModule]] = [
    CreditCardModule,
    HealthInsuranceModule,
    TermLifeModule,
    PersonalLoanModule,
]


class Registry:
    def __init__(self, data_dir: Path) -> None:
        self.modules: dict[str, ProductModule] = {cls.product_type: cls(data_dir) for cls in PRODUCT_CLASSES}

    def get(self, product_type: str) -> ProductModule:
        if product_type not in self.modules:
            raise KeyError(product_type)
        return self.modules[product_type]

    def __iter__(self):
        return iter(self.modules.values())

    def find_item(self, product_id: str):
        for m in self.modules.values():
            if product_id in m.by_id:
                return m, m.by_id[product_id]
        return None, None
