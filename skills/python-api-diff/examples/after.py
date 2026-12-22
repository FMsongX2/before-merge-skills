class Catalog:
    def __init__(self, region):
        self.region = region

    async def price(self, sku, *, unit="USD"):
        return f"{self.region}:{sku}:{unit}"


def normalize(text, /, *, trim=True):
    return (text.strip() if trim else text).lower()
