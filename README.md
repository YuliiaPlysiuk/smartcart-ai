krogers response for products API

response
│
├── "data"                  ← list of PRODUCTS
│     │
│     └── product
│          ├── productId
│          ├── upc
│          ├── description
│          ├── brand
│          ├── categories
│          │
│          ├── "items"      ← list of purchasable ITEM variants
│          │     │
│          │     └── item
│          │          ├── itemId
│          │          ├── price
│          │          ├── size
│          │          ├── inventory
│          │          └── fulfillment
│          │
│          ├── temperature
│          ├── ratingsAndReviews
│          ├── allergens
│          └── nutritionInformation
│
└── meta