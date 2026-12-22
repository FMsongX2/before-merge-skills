class Catalog:
    def __init__(self, region="us"):
        self.region = region

    def price(self, sku, *, currency="USD"):
        return f"{self.region}:{sku}:{currency}"


def normalize(label, /):
    return label.strip().lower()
