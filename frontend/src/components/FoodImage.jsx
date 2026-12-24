import React from 'react'
import { handleImgFallback } from '../utils/foodImages.js'

/**
 * Serves WebP as the primary source with an automatic compressed JPEG fallback,
 * lazy loading below the fold, and safe onError fallback.
 */
export default function FoodImage({
  sources,
  alt,
  className,
  fallbackCuisine = '',
  loading = 'lazy',
  width,
  height,
}) {
  return (
    <picture>
      {sources?.webp && <source srcSet={sources.webp} type="image/webp" />}
      <img
        src={sources?.jpg || sources?.webp}
        alt={alt}
        className={className}
        loading={loading}
        decoding="async"
        width={width}
        height={height}
        onError={(e) => handleImgFallback(e, fallbackCuisine)}
      />
    </picture>
  )
}
