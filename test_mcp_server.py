import asyncio
from fastmcp import Client
from mcp_server import mcp

async def run_tests():
    print("=== TESTARE MCP SERVER METEO ===")
    async with Client(mcp) as client:
        # 1. Test summarize_series
        print("\n--- 1. Test summarize_series ---")
        res_sum = await client.call_tool("summarize_series", {"valori": [10.5, 20.0, 15.2, 8.3]})
        print("summarize_series result:", ascii(res_sum))

        # 2. Test geocode (MISS apoi HIT)
        print("\n--- 2. Test geocode ---")
        res_geo_1 = await client.call_tool("geocode", {"oras": "Buzau"})
        print("geocode Buzau (MISS):", ascii(res_geo_1))
        res_geo_2 = await client.call_tool("geocode", {"oras": "Buzau"})
        print("geocode Buzau (HIT):", ascii(res_geo_2))

        # Test geocode not found
        res_geo_nf = await client.call_tool("geocode", {"oras": "OrasInexistent12345"})
        print("geocode not found:", ascii(res_geo_nf))

        # 3. Test get_forecast
        print("\n--- 3. Test get_forecast ---")
        # Lat/Lon pentru Buzau (approx 45.15, 26.83)
        res_fc = await client.call_tool("get_forecast", {"lat": 45.15, "lon": 26.83, "zile": 5})
        print("get_forecast (MISS):", ascii(res_fc))
        res_fc_hit = await client.call_tool("get_forecast", {"lat": 45.15, "lon": 26.83, "zile": 5})
        print("get_forecast (HIT):", ascii(res_fc_hit))

        # 4. Test get_history
        print("\n--- 4. Test get_history ---")
        res_hist = await client.call_tool("get_history", {"lat": 45.15, "lon": 26.83, "data_start": "2024-01-01", "data_end": "2024-01-03"})
        print("get_history (MISS):", ascii(res_hist))
        res_hist_hit = await client.call_tool("get_history", {"lat": 45.15, "lon": 26.83, "data_start": "2024-01-01", "data_end": "2024-01-03"})
        print("get_history (HIT):", ascii(res_hist_hit))

    print("\nToate testele s-au finalizat cu succes!")

if __name__ == "__main__":
    asyncio.run(run_tests())
