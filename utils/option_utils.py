

import math
import numpy as np
from scipy.stats import norm
from scipy.optimize import brentq
import logging

logger = logging.getLogger('OptionUtils')

def bs_price(S, K, T, sigma, r=0.0, q=0.0, option_type="call"):
    """
    Black-Scholes option pricing formula.
    
    Args:
        S: Spot price
        K: Strike price
        T: Time to expiry (years)
        sigma: Volatility
        r: Risk-free rate
        q: Dividend yield
        option_type: 'call' or 'put'
    """
    if T <= 0:
        # At expiry, return intrinsic value
        if option_type.lower().startswith('c'):
            return max(0.0, S * math.exp(-q * T) - K * math.exp(-r * T))
        else:
            return max(0.0, K * math.exp(-r * T) - S * math.exp(-q * T))
    
    if sigma <= 0:
        # Zero volatility case
        forward = S * math.exp((r - q) * T)
        if option_type.lower().startswith('c'):
            return max(0.0, forward - K) * math.exp(-r * T)
        else:
            return max(0.0, K - forward) * math.exp(-r * T)
    
    try:
        d1 = (math.log(S / K) + (r - q + 0.5 * sigma**2) * T) / (sigma * math.sqrt(T))
        d2 = d1 - sigma * math.sqrt(T)
        
        if option_type.lower().startswith('c'):
            price = S * math.exp(-q * T) * norm.cdf(d1) - K * math.exp(-r * T) * norm.cdf(d2)
        else:
            price = K * math.exp(-r * T) * norm.cdf(-d2) - S * math.exp(-q * T) * norm.cdf(-d1)
        
        return max(price, 0.0)  # Ensure non-negative
        
    except Exception as e:
        logger.debug(f"BS price calculation failed: {e}")
        return 0.0

def black_scholes_iv(S, K, T, price, r=0.0, q=0.0, option_type="call", max_iterations=100):
    """
    Calculate Black-Scholes implied volatility using Brent's method.
    
    Args:
        S: Spot price
        K: Strike price  
        T: Time to expiry (years)
        price: Market price of option
        r: Risk-free rate
        q: Dividend yield
        option_type: 'call' or 'put'
        max_iterations: Maximum iterations for root finding
    """
    if price is None or np.isnan(price) or price <= 0:
        return np.nan
    
    if T <= 0 or S <= 0 or K <= 0:
        return np.nan
    
    # Calculate intrinsic value
    if option_type.lower().startswith('c'):
        intrinsic = max(0.0, S * math.exp(-q * T) - K * math.exp(-r * T))
    else:
        intrinsic = max(0.0, K * math.exp(-r * T) - S * math.exp(-q * T))
    
    # Check if price is below intrinsic (likely stale or bad data)
    if price < intrinsic * 0.95:  # Allow small tolerance for bid-ask spread
        return np.nan
    
    # For deep ITM options, use a different approach
    forward = S * math.exp((r - q) * T)
    moneyness = K / forward
    
    # Adjust bounds based on moneyness
    if moneyness < 0.8:  # Deep ITM calls / OTM puts
        vol_low, vol_high = 1e-4, 3.0
    elif moneyness > 1.2:  # Deep OTM calls / ITM puts
        vol_low, vol_high = 1e-4, 5.0
    else:  # Near ATM
        vol_low, vol_high = 1e-4, 2.0
    
    def objective(vol):
        try:
            model_price = bs_price(S, K, T, vol, r, q, option_type)
            return model_price - price
        except Exception:
            return 1e10
    
    try:
        # Check bounds
        f_low = objective(vol_low)
        f_high = objective(vol_high)
        
        # If same sign, try to expand bounds
        if f_low * f_high > 0:
            # Try higher volatility
            vol_high = 10.0
            f_high = objective(vol_high)
            
            if f_low * f_high > 0:
                # Still same sign, try different approach
                return _fallback_iv_calculation(S, K, T, price, r, q, option_type)
        
        # Use Brent's method for root finding
        iv = brentq(objective, vol_low, vol_high, maxiter=max_iterations, xtol=1e-8)
        
        # Sanity check result
        if 0 < iv < 10:  # Reasonable IV range
            return float(iv)
        else:
            return np.nan
            
    except Exception as e:
        logger.debug(f"Primary IV calculation failed: {e}")
        return _fallback_iv_calculation(S, K, T, price, r, q, option_type)

def _fallback_iv_calculation(S, K, T, price, r, q, option_type, max_iter=50):
    """
    Fallback IV calculation using bisection method.
    """
    try:
        vol_low, vol_high = 1e-6, 10.0
        
        for i in range(max_iter):
            vol_mid = 0.5 * (vol_low + vol_high)
            
            try:
                price_mid = bs_price(S, K, T, vol_mid, r, q, option_type)
                
                if abs(price_mid - price) < 1e-6:
                    return float(vol_mid)
                
                if price_mid > price:
                    vol_high = vol_mid
                else:
                    vol_low = vol_mid
                    
                if vol_high - vol_low < 1e-8:
                    return float(0.5 * (vol_low + vol_high))
                    
            except Exception:
                return np.nan
        
        return float(0.5 * (vol_low + vol_high))
        
    except Exception as e:
        logger.debug(f"Fallback IV calculation failed: {e}")
        return np.nan

def bs_delta(S, K, T, sigma, r=0.0, q=0.0, option_type="call"):
    """Calculate Black-Scholes delta."""
    if T <= 0 or sigma <= 0:
        return np.nan
    
    try:
        d1 = (math.log(S / K) + (r - q + 0.5 * sigma**2) * T) / (sigma * math.sqrt(T))
        
        if option_type.lower().startswith('c'):
            return math.exp(-q * T) * norm.cdf(d1)
        else:
            return -math.exp(-q * T) * norm.cdf(-d1)
            
    except Exception:
        return np.nan

def bs_gamma(S, K, T, sigma, r=0.0, q=0.0):
    """Calculate Black-Scholes gamma."""
    if T <= 0 or sigma <= 0:
        return np.nan
    
    try:
        d1 = (math.log(S / K) + (r - q + 0.5 * sigma**2) * T) / (sigma * math.sqrt(T))
        return math.exp(-q * T) * norm.pdf(d1) / (S * sigma * math.sqrt(T))
    except Exception:
        return np.nan

def bs_theta(S, K, T, sigma, r=0.0, q=0.0, option_type="call"):
    """Calculate Black-Scholes theta (per day)."""
    if T <= 0 or sigma <= 0:
        return np.nan
    
    try:
        d1 = (math.log(S / K) + (r - q + 0.5 * sigma**2) * T) / (sigma * math.sqrt(T))
        d2 = d1 - sigma * math.sqrt(T)
        
        term1 = -math.exp(-q * T) * S * norm.pdf(d1) * sigma / (2 * math.sqrt(T))
        
        if option_type.lower().startswith('c'):
            term2 = q * S * math.exp(-q * T) * norm.cdf(d1)
            term3 = -r * K * math.exp(-r * T) * norm.cdf(d2)
        else:
            term2 = -q * S * math.exp(-q * T) * norm.cdf(-d1)
            term3 = r * K * math.exp(-r * T) * norm.cdf(-d2)
        
        theta_annual = term1 + term2 + term3
        return theta_annual / 365.0  # Convert to per day
        
    except Exception:
        return np.nan

def bs_vega(S, K, T, sigma, r=0.0, q=0.0):
    """Calculate Black-Scholes vega (per 1% vol change)."""
    if T <= 0 or sigma <= 0:
        return np.nan
    
    try:
        d1 = (math.log(S / K) + (r - q + 0.5 * sigma**2) * T) / (sigma * math.sqrt(T))
        vega = S * math.exp(-q * T) * norm.pdf(d1) * math.sqrt(T)
        return vega / 100.0  # Per 1% change in volatility
    except Exception:
        return np.nan

def validate_option_data(S, K, T, price, volume=0, oi=0):
    """
    Validate option data quality and return quality score.
    
    Returns:
        dict: Quality metrics including score (0-1), warnings, and flags
    """
    warnings = []
    flags = []
    score = 1.0
    
    # Basic parameter checks
    if S <= 0 or K <= 0 or T < 0:
        warnings.append("Invalid basic parameters")
        score *= 0.1
    
    if price <= 0:
        warnings.append("Non-positive price")
        score *= 0.2
    
    # Volume and OI checks
    if volume == 0:
        warnings.append("Zero volume")
        score *= 0.8
        flags.append("stale")
    
    if oi == 0:
        warnings.append("Zero open interest")
        score *= 0.9
    
    # Moneyness checks
    if S > 0 and K > 0:
        moneyness = K / S
        if moneyness < 0.7 or moneyness > 1.5:
            flags.append("extreme_moneyness")
            if moneyness < 0.5 or moneyness > 2.0:
                score *= 0.7
    
    # Time to expiry checks
    if T < 1/365:  # Less than 1 day
        flags.append("expiring")
        score *= 0.8
    elif T > 2:  # More than 2 years
        flags.append("long_dated")
        score *= 0.9
    
    return {
        'score': score,
        'warnings': warnings,
        'flags': flags,
        'is_valid': score > 0.3
    }