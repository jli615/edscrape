#!/usr/bin/env python3
"""
Parse CSV to extract model name and homework number from titles.
"""

import pandas as pd
import re
import sys

def extract_model_and_hw(title: str) -> tuple[str, str]:
    """
    Extract model name and homework number from title.
    
    Examples:
    - "ChatGPT 5.1 Thinking extended on HW 4" -> ("ChatGPT 5.1 Thinking", "4")
    - "Gemini 3 Pro on HW 2 Written Questions" -> ("Gemini 3 Pro", "2")
    - "Deepseek v3.2 on HW0" -> ("Deepseek v3.2", "0")
    - "Gemini 3 Pro on the written part of HW 10" -> ("Gemini 3 Pro", "10")
    """
    if pd.isna(title) or not title.strip():
        return ("", "")
    
    title = title.strip()
    
    # Pattern to match "on HW" or "on Homework" followed by optional text and a number
    # Also handle "on the written part of HW" or similar variations
    patterns = [
        r"(.+?)\s+on\s+(?:the\s+(?:written\s+part\s+of\s+)?)?HW\s*(\d+)",  # "on HW 4" or "on the written part of HW 10"
        r"(.+?)\s+on\s+Homework\s+(\d+)",  # "on Homework 1"
        r"(.+?)\s+on\s+HW(\d+)",  # "on HW0" (no space)
        r"(.+?)\s+for\s+HW\s*(\d+)",  # "for HW 4"
        r"(.+?)\s+for\s+Homework\s+(\d+)",  # "for Homework 1"
        r"(.+?)\s+with\s+(?:the\s+help\s+of\s+)?(.+)",  # "with Grok" or "with the help of Claude AI" - model comes after "with"
        r"HW\s*(\d+)\s*[:]\s*(.+)",  # "HW5: ChatGPT 5" - HW number first
        r"Homework\s+(\d+)\s+(.+)",  # "Homework 10 ChatGPT 5.1 Thinking" - Homework number first
        r"HW\s*(\d+)\s+using\s+(.+)",  # "HW11 using GPT 5.1 Thinking"
        r"(.+?)\s+Homework\s+(\d+)",  # "Gemini 3 Pro(Thinking) Homework 1" - no "on"
        r"Hw\s*(\d+)\s+with\s+(.+)",  # "Hw 6 with Grok" or "Hw2 with Gemini Pro 3 Thinking Mode"
        r"HW\s*(\d+)\s+(.+)",  # "HW 3 ChatGPT 5" - HW number first, no colon
        r"HW\s*(\d+)\s*,\s*(.+)",  # "HW6, gpt-oss-120b" - comma separator
        r"HW\s*(\d+)\s+non-coding\s+solution\s+from\s+(.+)",  # "HW 0 non-coding solution from GPT5-Think"
        r"HW\s*(\d+)\s+from\s+(.+)",  # "HW X from Model" - "from" pattern
    ]
    
    for i, pattern in enumerate(patterns):
        match = re.search(pattern, title, re.IGNORECASE)
        if match:
            # Patterns 0-4: model first, then HW number
            # Patterns 5: "with" pattern - model is in group 2, need to extract HW from group 1 or title
            # Patterns 6-7: HW number first, then model
            # Pattern 8: "using" pattern - HW number first, model second
            # Pattern 9: model first, Homework number second
            # Pattern 10: "Hw X with" pattern - HW number first, model second
            
            if i in [0, 1, 2, 3, 4, 9]:  # Standard: model first, HW number second
                model = match.group(1).strip()
                hw_num = match.group(2).strip()
                return (model, hw_num)
            elif i == 5:  # "with" pattern - need to find HW number separately
                model = match.group(2).strip()
                # Try to find HW number before "with"
                hw_match = re.search(r"(?:HW|Hw|Homework)\s*(\d+)", title[:match.start()], re.IGNORECASE)
                if hw_match:
                    hw_num = hw_match.group(1).strip()
                    return (model, hw_num)
                else:
                    # No HW found, return model only
                    return (model, "")
            elif i in [6, 7, 8, 10, 11, 12, 13, 14]:  # HW number first, model second
                hw_num = match.group(1).strip()
                model = match.group(2).strip()
                return (model, hw_num)
    
    # Fallback: try to find just "HW" followed by a number anywhere
    hw_match = re.search(r"HW\s*(\d+)", title, re.IGNORECASE)
    if hw_match:
        # Try to extract model name before "HW"
        model_match = re.match(r"(.+?)(?:\s+on|\s+for|$)", title[:hw_match.start()])
        if model_match:
            model = model_match.group(1).strip()
            hw_num = hw_match.group(1).strip()
            return (model, hw_num)
        else:
            # Just return the HW number
            return ("", hw_match.group(1).strip())
    
    # If no match found, return empty strings
    return ("", "")


def extract_base_model_and_version(model_name: str) -> tuple[str, str]:
    """
    Extract base model name and version from full model name.
    
    Examples:
    - "Claude Opus 4.5" -> ("Claude", "Opus 4.5")
    - "Gemini 3 Pro" -> ("Gemini", "3 Pro")
    - "ChatGPT 5.1 Thinking" -> ("ChatGPT", "5.1 Thinking")
    - "Deepseek v3.2" -> ("Deepseek", "v3.2")
    - "GPT-5" -> ("GPT", "5")
    - "Qwen" -> ("Qwen", "")
    """
    if pd.isna(model_name) or not model_name.strip():
        return ("", "")
    
    model_name = model_name.strip()
    
    # List of known base model names (case-insensitive matching)
    # Order matters - more specific names first
    base_models = [
        "ChatGPT", "GPT", "Gemini", "Claude", "Grok", "Deepseek", "DeepSeek", 
        "Qwen", "Mistral", "Kimi", "Perplexity", "Gemma"
    ]
    
    # Try to match base model at the start
    for base in base_models:
        # First check for exact match (no version)
        if model_name.lower() == base.lower():
            base_match = re.match(rf"^({re.escape(base)})", model_name, re.IGNORECASE)
            if base_match:
                actual_base = base_match.group(1)
                if actual_base.lower() == "gpt":
                    if "chat" in model_name.lower()[:10]:
                        actual_base = "ChatGPT"
                    else:
                        actual_base = "GPT"
                elif actual_base.lower() in ["deepseek", "deepseek"]:
                    actual_base = "Deepseek"
                return (actual_base, "")
        
        # Match base model at start (case-insensitive), must have separator (space or dash)
        # This ensures we don't match partial words
        pattern = rf"^{re.escape(base)}(?:\s+|-)(.*)$"
        match = re.match(pattern, model_name, re.IGNORECASE)
        if match:
            version = match.group(1).strip()
            # Return the original casing for the base model
            # Find the actual casing from the original string
            base_match = re.match(rf"^({re.escape(base)})", model_name, re.IGNORECASE)
            if base_match:
                actual_base = base_match.group(1)
                # Normalize common variations
                if actual_base.lower() == "gpt":
                    # Check if it's ChatGPT or just GPT
                    if "chat" in model_name.lower()[:10]:  # Check first 10 chars
                        actual_base = "ChatGPT"
                    else:
                        actual_base = "GPT"
                elif actual_base.lower() in ["deepseek", "deepseek"]:
                    actual_base = "Deepseek"
                elif actual_base.lower() == "mistral":
                    # Check for "Mistral AI" variations
                    if "mistral ai" in model_name.lower():
                        actual_base = "Mistral"
                return (actual_base, version)
    
    # Fallback: if no known base model found, try to extract first word as base
    # This handles edge cases
    first_word_match = re.match(r"^([A-Za-z]+(?:-[A-Za-z]+)?)\s*(.*)$", model_name)
    if first_word_match:
        potential_base = first_word_match.group(1)
        version = first_word_match.group(2).strip()
        return (potential_base, version)
    
    # If nothing matches, return the whole thing as base model
    return (model_name, "")


def extract_version(model_name: str) -> str:
    """
    Extract version number from model name.
    
    Examples:
    - "Gemini 3 Pro" -> "3 Pro"
    - "ChatGPT 5.1 Thinking" -> "5.1 Thinking"
    - "Deepseek v3.2" -> "3.2"
    - "Claude Opus 4.5" -> "4.5"
    - "ChatGPT-5.1 Thinking" -> "5.1 Thinking"
    - "GPT-5" -> "5"
    - "ChatGPT 4o" -> "4o"
    """
    if pd.isna(model_name) or not model_name.strip():
        return ""
    
    model_name = model_name.strip()
    
    # Pattern 1: Look for "v" followed by version number (e.g., "v3.2", "v3")
    # Capture the version number part after "v"
    v_pattern = r"v\s*(\d+(?:\.\d+)?)\s*(.*)"
    match = re.search(v_pattern, model_name, re.IGNORECASE)
    if match:
        version_num = match.group(1)
        rest = match.group(2).strip()
        if rest:
            return f"{version_num} {rest}"
        return version_num
    
    # Pattern 2: Look for number (with optional decimal) followed by:
    #   - Descriptive words (like "Pro", "Thinking extended", "pro", etc.)
    #   - A single lowercase letter at the end (like "4o", "5x") - treat as part of version
    # This handles "Gemini 3 Pro", "ChatGPT 5.1 Thinking extended", "ChatGPT 4o", "Gemini 3 pro", etc.
    # Match: number (with optional decimal) + optional descriptive words or single letter
    # Capture words until we hit parentheses, special chars, or end of string
    # Try to match words first (at least 2 chars or capitalized), then single letter
    version_pattern = r"(\d+(?:\.\d+)?)\s*([A-Za-z][a-z]+(?:\s+[a-z]+)*|[a-z](?=\s|$|[^a-z]))?"
    match = re.search(version_pattern, model_name)
    if match:
        version_num = match.group(1)
        descriptive = match.group(2).strip() if match.group(2) else ""
        if descriptive:
            # Stop at parentheses or other special patterns
            if '(' in descriptive:
                descriptive = descriptive.split('(')[0].strip()
            # If it's a single lowercase letter, attach directly (no space)
            if len(descriptive) == 1 and descriptive.islower():
                return f"{version_num}{descriptive}"
            return f"{version_num} {descriptive}"
        return version_num
    
    # Pattern 3: Look for version-like patterns at the end (e.g., "GPT-5")
    # This handles cases where version comes after a dash
    dash_pattern = r"-(\d+(?:\.\d+)?)\s*(.*)"
    match = re.search(dash_pattern, model_name)
    if match:
        version_num = match.group(1)
        rest = match.group(2).strip()
        if rest:
            return f"{version_num} {rest}"
        return version_num
    
    return ""


def main():
    input_file = "special_participation_a.csv"
    output_file = "special_participation_a.csv"  # Overwrite original
    
    print(f"Reading {input_file}...")
    df = pd.read_csv(input_file)
    
    print(f"Processing {len(df)} rows...")
    
    # Extract model and hw_number
    results = df['title_clean'].apply(extract_model_and_hw)
    df['model'] = [r[0] for r in results]
    df['hw_number'] = [r[1] for r in results]
    
    # Extract base model and version from model names
    base_version_results = df['model'].apply(extract_base_model_and_version)
    df['base_model'] = [r[0] for r in base_version_results]
    df['version'] = [r[1] for r in base_version_results]
    
    # Reorder columns: put model, base_model, version, and hw_number after title_clean
    cols = list(df.columns)
    cols.remove('model')
    cols.remove('hw_number')
    if 'version' in cols:
        cols.remove('version')
    if 'base_model' in cols:
        cols.remove('base_model')
    # Insert after title_clean
    title_idx = cols.index('title_clean')
    cols.insert(title_idx + 1, 'model')
    cols.insert(title_idx + 2, 'base_model')
    cols.insert(title_idx + 3, 'version')
    cols.insert(title_idx + 4, 'hw_number')
    df = df[cols]
    
    # Show some examples
    print("\nSample extractions:")
    sample_df = df[df['model'].astype(str).str.len() > 0].head(10)
    for idx, row in sample_df.iterrows():
        print(f"  '{row['title_clean'][:60]}...'")
        print(f"    -> Model: '{row['model']}', Base: '{row['base_model']}', Version: '{row['version']}', HW: '{row['hw_number']}'")
    
    # Show rows that didn't match
    unmatched = df[df['model'].astype(str).str.len() == 0]
    if len(unmatched) > 0:
        print(f"\nWarning: {len(unmatched)} rows could not be parsed:")
        for idx, row in unmatched.head(10).iterrows():
            print(f"  '{row['title_clean']}'")
    
    # Show base model and version extraction examples
    print("\nBase model and version extraction examples:")
    version_examples = df[df['base_model'].astype(str).str.len() > 0].head(15)
    for idx, row in version_examples.iterrows():
        print(f"  Model: '{row['model']}' -> Base: '{row['base_model']}', Version: '{row['version']}'")
    
    # Save
    df.to_csv(output_file, index=False)
    print(f"\nSaved to {output_file}")
    print(f"Added columns: 'model', 'base_model', 'version', and 'hw_number'")


if __name__ == "__main__":
    main()

