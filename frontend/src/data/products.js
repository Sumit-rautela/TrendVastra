const demoSizeOptions = Object.freeze(["XS", "S", "M", "L", "XL"]);

const catalogueProducts = [
  {
    id: 'linen-set',
    name: 'Sage Linen Co-ord Set',
    price: 2499,
    category: 'Women',
    color: 'Sage',
    style: 'Minimal',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1485968579580-b6d095142e6e?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'silk-dress',
    name: 'Midnight Satin Slip Dress',
    price: 3299,
    category: 'Women',
    color: 'Black',
    style: 'Evening',
    rating: 4.9,
    image: 'https://images.unsplash.com/photo-1566174053879-31528523f8ae?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'cargo',
    name: 'Relaxed Utility Cargo',
    price: 1899,
    category: 'Men',
    color: 'Olive',
    style: 'Street',
    rating: 4.5,
    image: 'https://images.unsplash.com/photo-1624378439575-d8705ad7ae80?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'blazer',
    name: 'Cream Tailored Blazer',
    price: 3999,
    category: 'Women',
    color: 'Cream',
    style: 'Formal',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1591369822096-ffd140ec948f?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'sneakers',
    name: 'Everyday White Sneakers',
    price: 2799,
    category: 'Unisex',
    color: 'White',
    style: 'Casual',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1542291026-7eec264c27ff?auto=format&fit=crop&w=700&q=80'
  },

  // Additional Products

  {
    id: 'oversized-shirt',
    name: 'Oversized Cotton Shirt',
    price: 1599,
    category: 'Men',
    color: 'White',
    style: 'Casual',
    rating: 4.5,
    image: 'https://images.unsplash.com/photo-1602810318383-e386cc2a3ccf?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'wide-leg-pants',
    name: 'High-Waist Wide Leg Pants',
    price: 1999,
    category: 'Women',
    color: 'Beige',
    style: 'Minimal',
    rating: 4.6,
    image: 'https://images.unsplash.com/photo-1594633312681-425c7b97ccd1?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'leather-jacket',
    name: 'Classic Black Leather Jacket',
    price: 4499,
    category: 'Men',
    color: 'Black',
    style: 'Street',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1551028719-00167b16eac5?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'floral-dress',
    name: 'Summer Floral Midi Dress',
    price: 2299,
    category: 'Women',
    color: 'Floral',
    style: 'Casual',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1496747611176-843222e1e57c?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'hoodie',
    name: 'Essential Oversized Hoodie',
    price: 1799,
    category: 'Unisex',
    color: 'Grey',
    style: 'Street',
    rating: 4.6,
    image: 'https://images.unsplash.com/photo-1556821840-3a63f95609a7?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'formal-trousers',
    name: 'Slim Fit Formal Trousers',
    price: 1899,
    category: 'Men',
    color: 'Charcoal',
    style: 'Formal',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1473966968600-fa801b869a1a?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'street-tshirt',
    name: 'Graphic Street T-Shirt',
    price: 1199,
    category: 'Unisex',
    color: 'Black',
    style: 'Street',
    rating: 4.5,
    image: 'https://images.unsplash.com/photo-1503341504253-dff4815485f1?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'denim-jeans',
    name: 'Straight Fit Blue Jeans',
    price: 2099,
    category: 'Unisex',
    color: 'Blue',
    style: 'Casual',
    rating: 4.6,
    image: 'https://images.unsplash.com/photo-1542272604-787c3835535d?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'trench-coat',
    name: 'Classic Beige Trench Coat',
    price: 4999,
    category: 'Women',
    color: 'Beige',
    style: 'Formal',
    rating: 4.9,
    image: 'https://images.unsplash.com/photo-1591047139829-d91aecb6caea?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'summer-top',
    name: 'Flowy Summer Top',
    price: 1299,
    category: 'Women',
    color: 'Yellow',
    style: 'Casual',
    rating: 4.5,
    image: 'https://images.unsplash.com/photo-1529139574466-a303027c1d8b?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'evening-gown',
    name: 'Elegant Black Evening Gown',
    price: 5999,
    category: 'Women',
    color: 'Black',
    style: 'Evening',
    rating: 4.9,
    image: 'https://images.unsplash.com/photo-1566174053879-31528523f8ae?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'canvas-shoes',
    name: 'Classic Canvas Shoes',
    price: 1899,
    category: 'Unisex',
    color: 'Black',
    style: 'Casual',
    rating: 4.5,
    image: 'https://images.unsplash.com/photo-1525966222134-fcfa99b8ae77?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'puffer-jacket',
    name: 'Lightweight Puffer Jacket',
    price: 3299,
    category: 'Men',
    color: 'Black',
    style: 'Street',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1548883354-7622d03aca27?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'wrap-dress',
    name: 'Elegant Floral Wrap Dress',
    price: 2699,
    category: 'Women',
    color: 'Pink',
    style: 'Evening',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1515372039744-b8f02a3ae446?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'basic-tee',
    name: 'Premium Basic T-Shirt',
    price: 899,
    category: 'Unisex',
    color: 'White',
    style: 'Minimal',
    rating: 4.5,
    image: 'https://images.unsplash.com/photo-1521572163474-6864f9cf17ab?auto=format&fit=crop&w=700&q=80'
  },
  
  {
    id: 'knitted-dress',
    name: 'Ribbed Knit Midi Dress',
    price: 2899,
    category: 'Women',
    color: 'Brown',
    style: 'Minimal',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1595777457583-95e059d581b8?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'oversized-denim',
    name: 'Oversized Denim Shirt',
    price: 1999,
    category: 'Unisex',
    color: 'Blue',
    style: 'Casual',
    rating: 4.6,
    image: 'https://images.unsplash.com/photo-1601333144130-8cbb312386b6?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'suit-blazer',
    name: 'Modern Black Suit Blazer',
    price: 4299,
    category: 'Men',
    color: 'Black',
    style: 'Formal',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1507679799987-c73779587ccf?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'satin-blouse',
    name: 'Silk Satin Blouse',
    price: 2399,
    category: 'Women',
    color: 'Champagne',
    style: 'Formal',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1551488831-00ddcb6c6bd3?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'running-shoes',
    name: 'Urban Running Sneakers',
    price: 2999,
    category: 'Unisex',
    color: 'Grey',
    style: 'Casual',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1552346154-21d32810aba3?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'hoodie-black',
    name: 'Classic Black Hoodie',
    price: 1899,
    category: 'Men',
    color: 'Black',
    style: 'Street',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1556821840-3a63f95609a7?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'cropped-denim',
    name: 'Cropped Denim Jacket',
    price: 2499,
    category: 'Women',
    color: 'Blue',
    style: 'Casual',
    rating: 4.6,
    image: 'https://images.unsplash.com/photo-1543076447-215ad9ba6923?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'maxi-dress',
    name: 'Flowing Floral Maxi Dress',
    price: 3199,
    category: 'Women',
    color: 'Green',
    style: 'Evening',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1539008835657-9e8e9680c956?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'crewneck',
    name: 'Classic Cotton Crewneck',
    price: 1499,
    category: 'Unisex',
    color: 'Grey',
    style: 'Casual',
    rating: 4.5,
    image: 'https://images.unsplash.com/photo-1618354691373-d851c5c3a990?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'formal-shirt',
    name: 'Slim Fit Formal Shirt',
    price: 1599,
    category: 'Men',
    color: 'Blue',
    style: 'Formal',
    rating: 4.6,
    image: 'https://images.unsplash.com/photo-1603252109303-2751441dd157?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'bodycon-dress',
    name: 'Elegant Bodycon Dress',
    price: 2799,
    category: 'Women',
    color: 'Red',
    style: 'Evening',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1566174053879-31528523f8ae?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'utility-vest',
    name: 'Utility Pocket Vest',
    price: 2299,
    category: 'Unisex',
    color: 'Olive',
    style: 'Street',
    rating: 4.5,
    image: 'https://images.unsplash.com/photo-1551488831-00ddcb6c6bd3?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'pleated-pants',
    name: 'High-Waist Pleated Pants',
    price: 1999,
    category: 'Women',
    color: 'Cream',
    style: 'Formal',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1594633312681-425c7b97ccd1?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'flannel-shirt',
    name: 'Classic Checked Flannel',
    price: 1699,
    category: 'Men',
    color: 'Red',
    style: 'Casual',
    rating: 4.5,
    image: 'https://images.unsplash.com/photo-1598033129183-c4f50c736f10?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'crochet-top',
    name: 'Handmade Crochet Top',
    price: 1799,
    category: 'Women',
    color: 'Cream',
    style: 'Minimal',
    rating: 4.6,
    image: 'https://images.unsplash.com/photo-1551488831-00ddcb6c6bd3?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'track-pants',
    name: 'Essential Track Pants',
    price: 1399,
    category: 'Unisex',
    color: 'Black',
    style: 'Street',
    rating: 4.5,
    image: 'https://images.unsplash.com/photo-1552902865-b72c031ac5ea?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'wool-coat',
    name: 'Premium Wool Overcoat',
    price: 5499,
    category: 'Men',
    color: 'Camel',
    style: 'Formal',
    rating: 4.9,
    image: 'https://images.unsplash.com/photo-1539533113208-f6df8cc8b543?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'off-shoulder',
    name: 'Off-Shoulder Evening Top',
    price: 1899,
    category: 'Women',
    color: 'Black',
    style: 'Evening',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1485230895905-ec40ba36b9bc?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'denim-shorts',
    name: 'Relaxed Denim Shorts',
    price: 1299,
    category: 'Unisex',
    color: 'Blue',
    style: 'Casual',
    rating: 4.4,
    image: 'https://images.unsplash.com/photo-1565084888279-aca607ecce0c?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'turtleneck',
    name: 'Premium Ribbed Turtleneck',
    price: 1799,
    category: 'Men',
    color: 'Cream',
    style: 'Minimal',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1610652492500-ded49ceeb378?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'sweater-dress',
    name: 'Cozy Oversized Sweater Dress',
    price: 2599,
    category: 'Women',
    color: 'Grey',
    style: 'Casual',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1572804013427-4d7ca7268217?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'varsity-jacket',
    name: 'Classic Varsity Jacket',
    price: 2999,
    category: 'Unisex',
    color: 'Navy',
    style: 'Street',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1551028719-00167b16eac5?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'chiffon-blouse',
    name: 'Flowy Chiffon Blouse',
    price: 2099,
    category: 'Women',
    color: 'Pink',
    style: 'Formal',
    rating: 4.6,
    image: 'https://images.unsplash.com/photo-1551488831-00ddcb6c6bd3?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'canvas-jacket',
    name: 'Utility Canvas Jacket',
    price: 2799,
    category: 'Men',
    color: 'Brown',
    style: 'Street',
    rating: 4.6,
    image: 'https://images.unsplash.com/photo-1495105787522-5334e3ffa0ef?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'satin-cami',
    name: 'Minimal Satin Cami Top',
    price: 1499,
    category: 'Women',
    color: 'Black',
    style: 'Evening',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1566206091558-7f218b696731?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'mens-retro-sneaker',
    name: 'Retro Court Sneakers',
    price: 2499,
    category: 'Men',
    color: 'White',
    style: 'Casual',
    rating: 4.7,
    image: 'https://assets.myntassets.com/h_200,w_200,c_fill,g_auto/h_1440,q_100,w_1080/v1/assets/images/23427102/2023/6/22/d9f88f66-c277-408a-8b79-1611e69233271687430124862-Roadster-Men-Navy-Blue--White-Colourblocked-Lightweight-Casu-1.jpg'
  },
  {
    id: 'mens-running-shoes',
    name: 'Velocity Running Shoes',
    price: 2999,
    category: 'Men',
    color: 'Black',
    style: 'Sport',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1552674605-db6ffd4facb5?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'mens-high-top',
    name: 'Urban High-Top Sneakers',
    price: 2799,
    category: 'Men',
    color: 'Black',
    style: 'Street',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1525966222134-fcfa99b8ae77?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'mens-white-trainers',
    name: 'Minimal White Trainers',
    price: 2299,
    category: 'Men',
    color: 'White',
    style: 'Minimal',
    rating: 4.6,
    image: 'https://static.vecteezy.com/system/resources/thumbnails/045/697/745/small_2x/plain-neutral-toned-white-trainers-sneakers-on-boho-minimalist-background-for-wellness-fitness-self-care-space-minimal-aesthetic-productgraphy-photo.jpeg'
  },
  {
    id: 'mens-leather-loafers',
    name: 'Premium Leather Loafers',
    price: 3499,
    category: 'Men',
    color: 'Brown',
    style: 'Formal',
    rating: 4.9,
    image: 'https://images.unsplash.com/photo-1533867617858-e7b97e060509?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'mens-derby',
    name: 'Classic Leather Derby Shoes',
    price: 3799,
    category: 'Men',
    color: 'Black',
    style: 'Formal',
    rating: 4.8,
    image: 'https://www.bing.com/th/id/OIP.Hryxe8DiwAk7gRsDLzRvdgHaIX?w=193&h=218&c=8&rs=1&qlt=90&o=6&dpr=1.1&pid=ImgAns&rm=2'
  },
  {
    id: 'mens-hiking-shoes',
    name: 'Trail Hiker Sneakers',
    price: 3299,
    category: 'Men',
    color: 'Grey',
    style: 'Outdoor',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1551698618-1dfe5d97d256?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'mens-canvas-shoes',
    name: 'Classic Canvas Slip-Ons',
    price: 1599,
    category: 'Men',
    color: 'Navy',
    style: 'Casual',
    rating: 4.5,
    image: 'https://images.unsplash.com/photo-1525966222134-fcfa99b8ae77?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'mens-brown-boots',
    name: 'Rugged Leather Chelsea Boots',
    price: 4299,
    category: 'Men',
    color: 'Brown',
    style: 'Street',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1520639888713-7851133b1ed0?auto=format&fit=crop&w=700&q=80'
  },
    {
    id: 'womens-white-sneakers',
    name: 'Classic Platform Sneakers',
    price: 2499,
    category: 'Women',
    color: 'White',
    style: 'Casual',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1549298916-b41d501d3772?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'womens-running-shoes',
    name: 'Active Flex Running Shoes',
    price: 2799,
    category: 'Women',
    color: 'Pink',
    style: 'Sport',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1552346154-21d32810aba3?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'womens-platform-sneakers',
    name: 'Chunky Platform Sneakers',
    price: 2699,
    category: 'Women',
    color: 'Cream',
    style: 'Street',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1605408499391-6368c628ef42?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'womens-ballet-flats',
    name: 'Elegant Ballet Flats',
    price: 1799,
    category: 'Women',
    color: 'Black',
    style: 'Minimal',
    rating: 4.6,
    image: 'https://images.unsplash.com/photo-1560343090-f0409e92791a?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'womens-stiletto-heels',
    name: 'Classic Pointed Stiletto Heels',
    price: 2999,
    category: 'Women',
    color: 'Black',
    style: 'Evening',
    rating: 4.9,
    image: 'https://images.unsplash.com/photo-1543163521-1bf539c55dd2?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'womens-strappy-heels',
    name: 'Strappy Party Heels',
    price: 2599,
    category: 'Women',
    color: 'Red',
    style: 'Evening',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1515347619252-60a4bf4fff4f?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'womens-block-heels',
    name: 'Comfort Block Heel Sandals',
    price: 2199,
    category: 'Women',
    color: 'Beige',
    style: 'Formal',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1534653299134-96a171b61581?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'womens-loafers',
    name: 'Classic Leather Loafers',
    price: 2299,
    category: 'Women',
    color: 'Brown',
    style: 'Formal',
    rating: 4.6,
    image: 'https://images.unsplash.com/photo-1560769629-975ec94e6a86?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'womens-wedge-sneakers',
    name: 'Hidden Wedge Sneakers',
    price: 2899,
    category: 'Women',
    color: 'White',
    style: 'Street',
    rating: 4.7,
    image: 'https://images.unsplash.com/photo-1542291026-7eec264c27ff?auto=format&fit=crop&w=700&q=80'
  },
  {
    id: 'womens-ankle-boots',
    name: 'Classic Suede Ankle Boots',
    price: 3499,
    category: 'Women',
    color: 'Brown',
    style: 'Street',
    rating: 4.8,
    image: 'https://images.unsplash.com/photo-1608256246200-53e635b5b65f?auto=format&fit=crop&w=700&q=80'
  },
];

// Keep the authored catalogue fields available for UI that must distinguish
// product data from presentation-only defaults added to the display objects.
export const catalogueProductSource = catalogueProducts;

// The current local catalogue has no inventory/variant service. These are demo
// size choices only; they do not indicate stock availability.
export const products = catalogueProducts.map((product) => ({
  ...product,
  sizes: product.sizes || [...demoSizeOptions],
}));
