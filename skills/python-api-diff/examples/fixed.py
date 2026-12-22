class Catalog:
    def __init__(self, region="us"):
        self.region = region

    def price(self, sku, *, currency="USD"):
        return f"{self.region}:{sku}:{currency}"

    async def price_async(self, sku, *, currency="USD"):
        return self.price(sku, currency=currency)


def normalize(text, /, *, trim=True):
    return (text.strip() if trim else text).lower()
