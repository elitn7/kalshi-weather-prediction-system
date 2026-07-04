"""
Log feature importance for every trade prediction.

This captures WHY the model was confident, so we can compare:
- Feature values at entry
- Which features contributed most
- For winners vs losers

To be integrated into analyzer.py and main.py
"""
from __future__ import annotations

import sqlite3
import json
from datetime import datetime, timezone

import config


def init_feature_log_table():
    """Create table to store feature importance data."""
    conn = sqlite3.connect(config.DB_PATH)
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS trade_features (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                ts              TEXT NOT NULL,
                ticker          TEXT NOT NULL,
                city            TEXT,
                variable        TEXT,
                side            TEXT,
                model_prob      REAL,
                market_mid      REAL,
                model_edge      REAL,

                -- Feature values at entry time
                forecast_openmeteo      REAL,
                forecast_noaa           REAL,
                forecast_ecmwf          REAL,
                forecast_spread         REAL,
                forecast_consensus      REAL,

                -- Environmental features
                current_temp            REAL,
                dew_point               REAL,
                wind_speed              REAL,
                cloud_cover             REAL,

                -- Trend features
                forecast_trend          REAL,  -- previous_forecast - current_forecast
                temp_deviation          REAL,  -- how far from historical normal

                -- Ensemble features
                ensemble_agree          REAL,
                ensemble_members        INTEGER,

                -- Market features
                bid_ask_spread          INTEGER,
                volume                  INTEGER,
                book_imbalance          REAL,

                -- Feature importance (estimated)
                top_feature_1           TEXT,
                top_feature_1_value     REAL,
                top_feature_2           TEXT,
                top_feature_2_value     REAL,
                top_feature_3           TEXT,
                top_feature_3_value     REAL,

                -- Original data for debugging
                features_json           TEXT,
                strategy_version        TEXT
            )
        """)
        conn.commit()
    except sqlite3.OperationalError:
        pass  # Table already exists
    finally:
        conn.close()


def log_trade_features(
    ticker: str,
    city: str,
    variable: str,
    side: str,
    model_prob: float,
    market_mid: float,
    model_edge: float,
    ensemble_agree: float,
    ensemble_members: int,
    bid_ask_spread: int,
    volume: int,
    book_imbalance: float,
    features: dict,  # Raw features dict from analyzer
    strategy_version: str = ""
) -> None:
    """
    Log feature values for a trade to database.

    `features` dict should contain:
    {
        'forecast_openmeteo': 49.2,
        'forecast_noaa': 49.5,
        'forecast_ecmwf': 48.8,
        'current_temp': 71.3,
        'dew_point': 42.5,
        'wind_speed': 8.2,
        'cloud_cover': 12,
        'forecast_trend': -2.1,  # how much forecast changed from previous
        'ensemble_members': 82,
        'feature_contributions': {
            'forecast_consensus': 0.24,
            'recent_cooling': 0.18,
            'humidity': 0.08,
            ...
        }
    }
    """
    conn = sqlite3.connect(config.DB_PATH)

    forecast_values = [
        features.get('forecast_openmeteo'),
        features.get('forecast_noaa'),
        features.get('forecast_ecmwf')
    ]
    valid_forecasts = [f for f in forecast_values if f is not None]
    forecast_spread = max(valid_forecasts) - min(valid_forecasts) if len(valid_forecasts) > 1 else 0
    forecast_consensus = sum(valid_forecasts) / len(valid_forecasts) if valid_forecasts else 0

    # Extract top features
    feature_contribs = features.get('feature_contributions', {})
    sorted_features = sorted(feature_contribs.items(), key=lambda x: abs(x[1]), reverse=True)

    top_1_name = sorted_features[0][0] if len(sorted_features) > 0 else None
    top_1_value = sorted_features[0][1] if len(sorted_features) > 0 else None
    top_2_name = sorted_features[1][0] if len(sorted_features) > 1 else None
    top_2_value = sorted_features[1][1] if len(sorted_features) > 1 else None
    top_3_name = sorted_features[2][0] if len(sorted_features) > 2 else None
    top_3_value = sorted_features[2][1] if len(sorted_features) > 2 else None

    try:
        conn.execute("""
            INSERT INTO trade_features (
                ts, ticker, city, variable, side,
                model_prob, market_mid, model_edge,
                forecast_openmeteo, forecast_noaa, forecast_ecmwf, forecast_spread, forecast_consensus,
                current_temp, dew_point, wind_speed, cloud_cover,
                forecast_trend, temp_deviation,
                ensemble_agree, ensemble_members,
                bid_ask_spread, volume, book_imbalance,
                top_feature_1, top_feature_1_value,
                top_feature_2, top_feature_2_value,
                top_feature_3, top_feature_3_value,
                features_json, strategy_version
            ) VALUES (
                ?, ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?,
                ?, ?,
                ?, ?, ?,
                ?, ?,
                ?, ?,
                ?, ?,
                ?, ?
            )
        """, (
            datetime.now(timezone.utc).isoformat(),
            ticker, city, variable, side,
            model_prob, market_mid, model_edge,
            features.get('forecast_openmeteo'),
            features.get('forecast_noaa'),
            features.get('forecast_ecmwf'),
            forecast_spread,
            forecast_consensus,
            features.get('current_temp'),
            features.get('dew_point'),
            features.get('wind_speed'),
            features.get('cloud_cover'),
            features.get('forecast_trend'),
            features.get('temp_deviation'),
            ensemble_agree, ensemble_members,
            bid_ask_spread, volume, book_imbalance,
            top_1_name, top_1_value,
            top_2_name, top_2_value,
            top_3_name, top_3_value,
            json.dumps(features),
            strategy_version
        ))
        conn.commit()
    except Exception as e:
        print(f"Error logging features: {e}")
    finally:
        conn.close()


def compare_winners_vs_losers_features() -> str:
    """
    Compare feature patterns between winning and losing trades.

    Shows which features tend to appear in winners vs losers.
    """
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row

    # Get winner features
    winners = conn.execute("""
        SELECT tf.* FROM trade_features tf
        JOIN settlements s ON tf.ticker = s.ticker AND s.result = 'win'
        LIMIT 50
    """).fetchall()

    # Get loser features
    losers = conn.execute("""
        SELECT tf.* FROM trade_features tf
        JOIN settlements s ON tf.ticker = s.ticker AND s.result = 'loss'
        LIMIT 50
    """).fetchall()

    conn.close()

    if not winners or not losers:
        return "Insufficient feature data (need to log features at entry time)"

    # Calculate averages
    winner_data = {
        'count': len(winners),
        'model_prob': sum(w['model_prob'] for w in winners) / len(winners),
        'model_edge': sum(w['model_edge'] for w in winners) / len(winners),
        'ensemble_agree': sum(w['ensemble_agree'] for w in winners) / len(winners),
        'forecast_spread': sum(w['forecast_spread'] or 0 for w in winners) / len(winners),
    }

    loser_data = {
        'count': len(losers),
        'model_prob': sum(l['model_prob'] for l in losers) / len(losers),
        'model_edge': sum(l['model_edge'] for l in losers) / len(losers),
        'ensemble_agree': sum(l['ensemble_agree'] for l in losers) / len(losers),
        'forecast_spread': sum(l['forecast_spread'] or 0 for l in losers) / len(losers),
    }

    lines = [
        "\nFEATURE COMPARISON: Winners vs Losers",
        "=" * 70,
        f"Winners ({winner_data['count']} trades) vs Losers ({loser_data['count']} trades)",
        ""
    ]

    features_to_compare = [
        ('Model Prob', 'model_prob', lambda x: f"{x*100:.1f}%"),
        ('Model Edge', 'model_edge', lambda x: f"{x*100:.1f}%"),
        ('Ensemble Agree', 'ensemble_agree', lambda x: f"{x*100:.1f}%"),
        ('Forecast Spread', 'forecast_spread', lambda x: f"{x:.1f}°"),
    ]

    for label, key, fmt in features_to_compare:
        w_val = winner_data.get(key, 0)
        l_val = loser_data.get(key, 0)
        lines.append(f"{label:20} Winners: {fmt(w_val):12} Losers: {fmt(l_val):12}")

    return "\n".join(lines)


if __name__ == "__main__":
    init_feature_log_table()
    print("Feature logging table initialized.")
    print("\nTo use this in production:")
    print("1. Call init_feature_log_table() on startup")
    print("2. Call log_trade_features() when making each trade")
    print("3. Call compare_winners_vs_losers_features() to analyze")
