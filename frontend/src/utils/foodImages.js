import heroFeastWebp from '../assets/food/hero_feast.webp'
import heroFeastJpg from '../assets/food/hero_feast.jpg'
import biryaniWebp from '../assets/food/biryani.webp'
import biryaniJpg from '../assets/food/biryani.jpg'
import southIndianWebp from '../assets/food/south_indian.webp'
import southIndianJpg from '../assets/food/south_indian.jpg'
import northIndianWebp from '../assets/food/north_indian.webp'
import northIndianJpg from '../assets/food/north_indian.jpg'
import chineseWebp from '../assets/food/chinese.webp'
import chineseJpg from '../assets/food/chinese.jpg'
import streetFoodWebp from '../assets/food/street_food.webp'
import streetFoodJpg from '../assets/food/street_food.jpg'
import healthyWebp from '../assets/food/healthy.webp'
import healthyJpg from '../assets/food/healthy.jpg'
import seafoodWebp from '../assets/food/seafood.webp'
import seafoodJpg from '../assets/food/seafood.jpg'
import dessertsWebp from '../assets/food/desserts.webp'
import dessertsJpg from '../assets/food/desserts.jpg'
import choleBhatureWebp from '../assets/food/chole_bhature.webp'
import choleBhatureJpg from '../assets/food/chole_bhature.jpg'
import idliVadaWebp from '../assets/food/idli_vada.webp'
import idliVadaJpg from '../assets/food/idli_vada.jpg'
import friedRiceWebp from '../assets/food/fried_rice.webp'
import friedRiceJpg from '../assets/food/fried_rice.jpg'

const PAIR = {
  hero_feast: { webp: heroFeastWebp, jpg: heroFeastJpg },
  biryani: { webp: biryaniWebp, jpg: biryaniJpg },
  south_indian: { webp: southIndianWebp, jpg: southIndianJpg },
  north_indian: { webp: northIndianWebp, jpg: northIndianJpg },
  chinese: { webp: chineseWebp, jpg: chineseJpg },
  street_food: { webp: streetFoodWebp, jpg: streetFoodJpg },
  healthy: { webp: healthyWebp, jpg: healthyJpg },
  seafood: { webp: seafoodWebp, jpg: seafoodJpg },
  desserts: { webp: dessertsWebp, jpg: dessertsJpg },
  chole_bhature: { webp: choleBhatureWebp, jpg: choleBhatureJpg },
  idli_vada: { webp: idliVadaWebp, jpg: idliVadaJpg },
  fried_rice: { webp: friedRiceWebp, jpg: friedRiceJpg },
}

export const HERO_BANNER_SOURCES = PAIR.hero_feast
export const HERO_BANNER_IMAGE = PAIR.hero_feast.webp

export const CUISINE_SOURCES = {
  Biryani: PAIR.biryani,
  'South Indian': PAIR.south_indian,
  'North Indian': PAIR.north_indian,
  Chinese: PAIR.chinese,
  'Street Food': PAIR.street_food,
  Healthy: PAIR.healthy,
  Seafood: PAIR.seafood,
  Desserts: PAIR.desserts,
}

export const CUISINE_IMAGES = Object.fromEntries(
  Object.entries(CUISINE_SOURCES).map(([k, v]) => [k, v.webp])
)

export const CATEGORY_ITEMS = [
  { id: 'Biryani', label: 'Biryani', sources: PAIR.biryani, image: PAIR.biryani.webp },
  { id: 'South Indian', label: 'Dosa & Idli', sources: PAIR.idli_vada, image: PAIR.idli_vada.webp },
  { id: 'North Indian', label: 'North Indian', sources: PAIR.north_indian, image: PAIR.north_indian.webp },
  { id: 'Chinese', label: 'Chinese', sources: PAIR.chinese, image: PAIR.chinese.webp },
  { id: 'Street Food', label: 'Chaat & Pav', sources: PAIR.street_food, image: PAIR.street_food.webp },
  { id: 'Healthy', label: 'Healthy Bowls', sources: PAIR.healthy, image: PAIR.healthy.webp },
  { id: 'Seafood', label: 'Seafood', sources: PAIR.seafood, image: PAIR.seafood.webp },
  { id: 'Desserts', label: 'Desserts', sources: PAIR.desserts, image: PAIR.desserts.webp },
]

export function getCuisineImageSources(cuisine) {
  if (!cuisine) return PAIR.hero_feast
  return CUISINE_SOURCES[cuisine] || PAIR.hero_feast
}

export function getCuisineImage(cuisine) {
  return getCuisineImageSources(cuisine).webp
}

export function getDishImageSources(dishName, fallbackCuisine = '') {
  const name = (dishName || '').toLowerCase()

  if (name.includes('biryani')) return PAIR.biryani
  if (name.includes('idli') || name.includes('vada') || name.includes('upma')) {
    // Vada Pav belongs to street food, not South Indian idli-vada
    if (name.includes('vada pav')) return PAIR.street_food
    return PAIR.idli_vada
  }
  if (name.includes('dosa') || name.includes('lemon rice')) return PAIR.south_indian
  if (name.includes('fried rice') || name.includes('jeera rice')) return PAIR.fried_rice
  if (
    name.includes('noodle') ||
    name.includes('manchurian') ||
    name.includes('kung pao') ||
    name.includes('chilli paneer')
  ) {
    return PAIR.chinese
  }
  if (name.includes('prawn') || name.includes('fish') || name.includes('crab') || name.includes('coastal')) {
    return PAIR.seafood
  }
  if (
    name.includes('rasmalai') ||
    name.includes('gulab') ||
    name.includes('brownie') ||
    name.includes('custard') ||
    name.includes('chikki')
  ) {
    return PAIR.desserts
  }
  if (name.includes('chole') || name.includes('bhature') || name.includes('paratha')) {
    return PAIR.chole_bhature
  }
  if (
    name.includes('pav bhaji') ||
    name.includes('pani puri') ||
    name.includes('bhel') ||
    name.includes('dabeli') ||
    name.includes('vada pav') ||
    name.includes('kathi')
  ) {
    return PAIR.street_food
  }
  if (
    name.includes('salad') ||
    name.includes('khichdi') ||
    name.includes('sprouts') ||
    name.includes('quinoa') ||
    name.includes('grilled chicken bowl')
  ) {
    return PAIR.healthy
  }
  if (
    name.includes('paneer') ||
    name.includes('butter chicken') ||
    name.includes('dal') ||
    name.includes('rogan') ||
    name.includes('chettinad') ||
    name.includes('thali')
  ) {
    return PAIR.north_indian
  }

  return getCuisineImageSources(fallbackCuisine)
}

export function getDishImage(dishName, fallbackCuisine = '') {
  return getDishImageSources(dishName, fallbackCuisine).webp
}

export function getRestaurantImageSources(restaurant) {
  if (!restaurant) return PAIR.hero_feast
  const name = (restaurant.name || '').toLowerCase()
  // Respect actual restaurant cuisine first for accurate food photography
  if (restaurant.cuisine && CUISINE_SOURCES[restaurant.cuisine]) {
    return CUISINE_SOURCES[restaurant.cuisine]
  }
  if (name.includes('biryani')) return PAIR.biryani
  if (name.includes('dosa') || name.includes('idli')) return PAIR.idli_vada
  if (name.includes('chaat') || name.includes('pav')) return PAIR.street_food
  if (name.includes('sweet') || name.includes('dessert')) return PAIR.desserts
  return PAIR.hero_feast
}

export function getRestaurantImage(restaurant) {
  return getRestaurantImageSources(restaurant).webp
}

export function handleImgFallback(e, cuisine = '') {
  const target = e.currentTarget
  if (target.dataset.fallbackApplied === '1') return
  target.dataset.fallbackApplied = '1'
  target.src = getCuisineImageSources(cuisine).jpg
}

export function formatPriceBand(band = 2) {
  const count = Math.max(1, Math.min(4, Number(band) || 2))
  return '₹'.repeat(count)
}
