"""Custom dark-theme styling for the Streamlit Traffic Control Center."""

DARK_CSS = """
<style>
  .stApp {
    background-color: #0B1120;
    color: #F1F5F9;
  }
  [data-testid="stSidebar"] {
    background-color: #0F172A;
    border-right: 1px solid #1E293B;
  }
  .kpi-card {
    background-color: #131C2E;
    border: 1px solid #243146;
    border-radius: 10px;
    padding: 12px 14px;
  }
  .kpi-label {
    font-size: 12px;
    color: #94A3B8;
  }
  .kpi-value {
    font-size: 22px;
    font-weight: 700;
    color: #F8FAFC;
    font-variant-numeric: tabular-nums;
  }
</style>
"""
