"""Cloud masking functions for Landsat imagery."""

import ee


def mask_landsat_clouds(image: ee.Image) -> ee.Image:
    """
    Apply cloud mask to Landsat Collection 2 Level 2 images.

    Uses QA_PIXEL band bit flags to mask clouds, cloud shadows,
    and other artifacts.

    Args:
        image: Landsat image with QA_PIXEL band.

    Returns:
        Cloud-masked image with original bands.
    """
    qa = image.select("QA_PIXEL")

    # Bit positions for QA_PIXEL (Collection 2)
    # Bit 1: Dilated Cloud
    # Bit 3: Cloud
    # Bit 4: Cloud Shadow
    dilated_cloud_bit = 1 << 1
    cloud_bit = 1 << 3
    cloud_shadow_bit = 1 << 4

    # Create mask where these bits are NOT set
    mask = (
        qa.bitwiseAnd(dilated_cloud_bit)
        .eq(0)
        .And(qa.bitwiseAnd(cloud_bit).eq(0))
        .And(qa.bitwiseAnd(cloud_shadow_bit).eq(0))
    )

    return image.updateMask(mask)


def apply_scale_factors(image: ee.Image) -> ee.Image:
    """
    Apply scale factors to Landsat Collection 2 Level 2 surface reflectance.

    Collection 2 data is stored as integers and needs scaling.

    Args:
        image: Landsat image with SR bands.

    Returns:
        Image with properly scaled reflectance values (0-1 range).
    """
    optical_bands = image.select("SR_B.*").multiply(0.0000275).add(-0.2)
    return image.addBands(optical_bands, overwrite=True)
