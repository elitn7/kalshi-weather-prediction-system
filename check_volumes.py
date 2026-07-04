"""Quick check of actual Kalshi weather market volumes."""
import sys
from kalshi_client import KalshiClient
from collections import Counter

try:
    client = KalshiClient()
    markets = client.get_weather_markets()

    if not markets:
        print("❌ No markets fetched")
        sys.exit(1)

    volumes = [m.get("volume", 0) for m in markets]
    open_interests = [m.get("open_interest", 0) for m in markets]
    spreads = [m.get("yes_ask") - m.get("yes_bid") for m in markets if m.get("yes_ask") and m.get("yes_bid")]

    volume_dist = Counter(volumes)
    oi_dist = Counter(open_interests)

    print(f"📊 Analyzed {len(markets)} Kalshi weather markets\n")

    print(f"VOLUME field:")
    for vol, count in sorted(volume_dist.items(), key=lambda x: x[1], reverse=True)[:5]:
        print(f"  {vol:4d} contracts: {count:3d} markets")
    non_zero_vol = [v for v in volumes if v > 0]
    print(f"  Non-zero volumes: {len(non_zero_vol)}/{len(markets)}")

    print(f"\nOPEN_INTEREST field:")
    for oi, count in sorted(oi_dist.items(), key=lambda x: x[1], reverse=True)[:10]:
        print(f"  {oi:4d} contracts: {count:3d} markets")
    non_zero_oi = [oi for oi in open_interests if oi > 0]
    if non_zero_oi:
        print(f"  Non-zero OI: {len(non_zero_oi)}/{len(markets)} ({len(non_zero_oi)/len(markets)*100:.1f}%)")
        print(f"  Average OI (non-zero): {sum(non_zero_oi)/len(non_zero_oi):.0f}")
        print(f"  Max OI: {max(open_interests)}")
        print(f"  Markets with OI >= 50: {sum(1 for oi in open_interests if oi >= 50)}")
        print(f"  Markets with OI >= 100: {sum(1 for oi in open_interests if oi >= 100)}")

    print(f"\nBID/ASK SPREADS (cents):")
    spread_dist = Counter([s for s in spreads])
    for sp, count in sorted(spread_dist.items(), key=lambda x: x[1], reverse=True)[:10]:
        print(f"  {sp:2d}¢: {count:3d} markets")

    client.close()

except Exception as e:
    print(f"❌ Error: {e}")
    import traceback
    traceback.print_exc()
