/*
 * Menu catalogue and demo seed data.
 * Prices are in Kenyan shillings and reflect a typical campus cafeteria.
 */
(function (root) {
  'use strict';

  var categories = [
    { id: 'all', label: 'All meals', icon: 'grid' },
    { id: 'breakfast', label: 'Breakfast', icon: 'sun' },
    { id: 'lunch', label: 'Lunch', icon: 'bowl' },
    { id: 'snacks', label: 'Snacks', icon: 'cookie' },
    { id: 'drinks', label: 'Drinks', icon: 'cup' }
  ];

  var menu = [
    {
      id: 'mandazi-chai', name: 'Mandazi & Chai', category: 'breakfast', price: 50,
      description: 'Two soft coconut mandazi served with a hot cup of spiced tea.',
      emoji: '🥐', tone: 'sunrise', tags: ['Vegetarian'], prepMins: 8, popular: true, available: true
    },
    {
      id: 'chapati-beans', name: 'Chapati & Beans', category: 'breakfast', price: 80,
      description: 'Two layered chapatis with slow-cooked beans in a rich tomato sauce.',
      emoji: '🫓', tone: 'earth', tags: ['Vegetarian', 'High protein'], prepMins: 10, popular: true, available: true
    },
    {
      id: 'sausage-eggs', name: 'Sausage & Eggs', category: 'breakfast', price: 120,
      description: 'Two beef sausages, scrambled eggs and a slice of brown bread.',
      emoji: '🍳', tone: 'sunrise', tags: ['High protein'], prepMins: 12, popular: false, available: true
    },
    {
      id: 'uji-power', name: 'Uji Power', category: 'breakfast', price: 40,
      description: 'Warm millet and sorghum porridge blended with groundnuts.',
      emoji: '🥣', tone: 'earth', tags: ['Vegetarian', 'Contains nuts'], prepMins: 5, popular: false, available: true
    },
    {
      id: 'ugali-sukuma-beef', name: 'Ugali, Sukuma & Beef', category: 'lunch', price: 180,
      description: 'Fresh ugali, sautéed sukuma wiki and tender beef stew.',
      emoji: '🍲', tone: 'forest', tags: ['High protein'], prepMins: 15, popular: true, available: true
    },
    {
      id: 'rice-chicken', name: 'Rice & Chicken Stew', category: 'lunch', price: 220,
      description: 'Steamed rice with a generous portion of chicken in coconut-tomato stew.',
      emoji: '🍛', tone: 'sunset', tags: ['High protein'], prepMins: 18, popular: true, available: true
    },
    {
      id: 'pilau', name: 'Pilau & Kachumbari', category: 'lunch', price: 200,
      description: 'Spiced beef pilau served with fresh tomato and onion kachumbari.',
      emoji: '🍚', tone: 'earth', tags: ['Spicy'], prepMins: 15, popular: true, available: true
    },
    {
      id: 'githeri', name: 'Githeri Special', category: 'lunch', price: 100,
      description: 'Maize and beans simmered with vegetables and a touch of curry.',
      emoji: '🥘', tone: 'forest', tags: ['Vegetarian', 'Vegan'], prepMins: 10, popular: false, available: true
    },
    {
      id: 'chapati-ndengu', name: 'Chapati & Ndengu', category: 'lunch', price: 130,
      description: 'Two chapatis with green gram stew and a side of cabbage.',
      emoji: '🫓', tone: 'forest', tags: ['Vegetarian'], prepMins: 12, popular: false, available: true
    },
    {
      id: 'fish-ugali', name: 'Fried Fish & Ugali', category: 'lunch', price: 250,
      description: 'Whole tilapia fried to order, served with ugali and greens.',
      emoji: '🐟', tone: 'ocean', tags: ['High protein'], prepMins: 22, popular: false, available: true
    },
    {
      id: 'samosa', name: 'Samosa (2 pcs)', category: 'snacks', price: 60,
      description: 'Crispy pastry triangles filled with spiced minced beef.',
      emoji: '🥟', tone: 'sunset', tags: [], prepMins: 6, popular: true, available: true
    },
    {
      id: 'smokie', name: 'Smokie Pasua', category: 'snacks', price: 50,
      description: 'Grilled smokie split and filled with kachumbari and chilli.',
      emoji: '🌭', tone: 'sunset', tags: ['Spicy'], prepMins: 5, popular: true, available: true
    },
    {
      id: 'chips-masala', name: 'Chips Masala', category: 'snacks', price: 150,
      description: 'Golden fries tossed in a tangy tomato masala sauce.',
      emoji: '🍟', tone: 'sunset', tags: ['Vegetarian', 'Spicy'], prepMins: 14, popular: true, available: true
    },
    {
      id: 'fruit-salad', name: 'Fresh Fruit Salad', category: 'snacks', price: 90,
      description: 'Seasonal pineapple, watermelon, mango and banana.',
      emoji: '🍉', tone: 'ocean', tags: ['Vegan', 'Gluten free'], prepMins: 5, popular: false, available: true
    },
    {
      id: 'passion-juice', name: 'Fresh Passion Juice', category: 'drinks', price: 70,
      description: 'Freshly squeezed passion fruit juice, lightly sweetened.',
      emoji: '🧃', tone: 'sunrise', tags: ['Vegan'], prepMins: 4, popular: true, available: true
    },
    {
      id: 'dawa-tea', name: 'Dawa Tea', category: 'drinks', price: 30,
      description: 'Ginger, lemon and honey tea — a campus favourite.',
      emoji: '🍵', tone: 'earth', tags: ['Vegetarian'], prepMins: 4, popular: false, available: true
    },
    {
      id: 'water', name: 'Bottled Water 500 ml', category: 'drinks', price: 50,
      description: 'Chilled mineral water.',
      emoji: '💧', tone: 'ocean', tags: ['Vegan'], prepMins: 1, popular: false, available: true
    },
    {
      id: 'soda', name: 'Soda 500 ml', category: 'drinks', price: 70,
      description: 'Chilled soft drink — Coca-Cola, Fanta or Sprite.',
      emoji: '🥤', tone: 'sunset', tags: ['Vegan'], prepMins: 1, popular: false, available: true
    }
  ];

  root.CafeteriaData = { categories: categories, menu: menu };
})(typeof self !== 'undefined' ? self : this);
