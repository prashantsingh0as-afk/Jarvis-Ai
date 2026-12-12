import sympy as sp
import matplotlib.pyplot as plt
import numpy as np
import re
import os
import requests
from groq import Groq
from dotenv import load_dotenv
from Backend.GroqConfig import GROQ_MODEL

load_dotenv(override=True)

x, y, z, t, n = sp.symbols('x y z t n')

WOLFRAM_API_KEY = os.getenv("WOLFRAM_API_KEY")

GROQ_KEYS = [
    os.getenv("GROQ_API_KEY_1"),
    os.getenv("GROQ_API_KEY_2"),
    os.getenv("GROQ_API_KEY_3"),
    os.getenv("GROQ_API_KEY_4"),
]
GROQ_KEYS = [k for k in GROQ_KEYS if k]
current_key_index = 0

def get_groq_client():
    return Groq(api_key=GROQ_KEYS[current_key_index])

def rotate_key():
    global current_key_index
    current_key_index = (current_key_index + 1) % len(GROQ_KEYS)


# ----------------------------
# Layer 2 — WolframAlpha
# ----------------------------
def wolfram_solve(query):
    try:
        url = "http://api.wolframalpha.com/v2/query"
        params = {
            "input": query,
            "appid": WOLFRAM_API_KEY,
            "format": "plaintext",
            "output": "JSON",
        }
        response = requests.get(url, params=params, timeout=10)
        data = response.json()

        pods = data.get("queryresult", {}).get("pods", [])
        if not pods:
            return None

        result_text = ""
        for pod in pods:
            title = pod.get("title", "")
            subpods = pod.get("subpods", [])
            for subpod in subpods:
                plaintext = subpod.get("plaintext", "").strip()
                if plaintext:
                    result_text += f"{title}:\n{plaintext}\n\n"

        return result_text.strip() if result_text.strip() else None

    except Exception as e:
        return None


# ----------------------------
# Layer 3 — Groq AI Fallback
# ----------------------------
def groq_math_fallback(query):
    tries = 0
    while tries < len(GROQ_KEYS):
        try:
            client = get_groq_client()
            response = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": """You are an expert mathematician.
Solve the given math problem with clear step by step solution.
Format your response like this:
Step 1: [explanation]
Step 2: [explanation]
Step 3: [explanation]
...
Final Answer: [answer]
Use plain text, no LaTeX.
Be concise but show all important steps."""
                    },
                    {
                        "role": "user",
                        "content": f"Solve step by step: {query}"
                    }
                ],
                max_tokens=1024,
                temperature=0.2,
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            error_str = str(e)
            if "rate_limit" in error_str.lower() or "429" in error_str:
                rotate_key()
                tries += 1
            else:
                return None
    return None


def clean_expr(text, keywords):
    text = text.lower()
    for kw in sorted(keywords, key=len, reverse=True):
        text = re.sub(r'\b' + re.escape(kw) + r'\b', '', text)
    text = text.strip()
    text = text.replace("^", "**").replace("×", "*").replace("÷", "/")
    text = text.replace("ln(", "log(")
    return text.strip()


def is_unsolved(result):
    result_str = str(result)
    unsolved_indicators = ["Integral(", "Derivative(", "integrate(", "diff("]
    return any(indicator in result_str for indicator in unsolved_indicators)


# ----------------------------
# Main Solver
# ----------------------------
def solve_math(query):
    query_lower = query.lower().strip()

    # Layer 1 — Sympy
    result = try_sympy(query, query_lower)
    if result:
        print("[MathEngine] Solved by Sympy")
        return result

    # Layer 2 — WolframAlpha + Groq steps
    print("[MathEngine] Sympy failed - trying WolframAlpha...")
    wolfram_result = wolfram_solve(query)

    if wolfram_result:
        print("[MathEngine] WolframAlpha answer found - getting steps from Groq...")
        step_query = f"""Solve this math problem step by step: {query}

The final answer is: {wolfram_result}

Now explain how to reach this answer with clear steps."""

        steps = groq_math_fallback(step_query)
        if steps:
            print("[MathEngine] Steps from Groq")
            return f"{steps}\n\nVerified Answer (WolframAlpha):\n{wolfram_result}"
        else:
            return wolfram_result

    # Layer 3 — Groq only
    print("[MathEngine] WolframAlpha failed - trying Groq AI...")
    result = groq_math_fallback(query)
    if result:
        print("[MathEngine] Solved by Groq AI")
        return result

    return "Sorry, could not solve this problem."


# ----------------------------
# Layer 1 — Sympy with Steps
# ----------------------------
def try_sympy(query, query_lower):
    try:
        # Differentiation
        if any(w in query_lower for w in ["differentiate", "derivative", "d/dx", "diff"]):
            expr_str = clean_expr(query, ["differentiate", "derivative", "d/dx", "diff", "find", "the", "of"])
            expr = sp.sympify(expr_str, locals={"x": x, "y": y, "z": z})
            result = sp.diff(expr, x)
            if is_unsolved(result):
                return None
            return (
                f"Differentiating {expr} with respect to x:\n"
                f"Step 1: Apply differentiation rules\n"
                f"Step 2: d/dx({expr}) = {result}\n"
                f"Answer: {result}"
            )

        # Integration
        if any(w in query_lower for w in ["integrate", "integral", "integration", "antiderivative"]):
            definite_match = re.search(r'from\s+([^\s]+)\s+to\s+([^\s]+)', query_lower)
            if definite_match:
                a = definite_match.group(1).strip()
                b = definite_match.group(2).strip()
                expr_str = query_lower[:definite_match.start()]
                expr_str = clean_expr(expr_str, ["integrate", "integral", "integration",
                                                  "antiderivative", "find", "the", "of"])
                expr = sp.sympify(expr_str, locals={"x": x})
                a_val = sp.sympify(a)
                b_val = sp.sympify(b)
                indefinite = sp.integrate(expr, x)
                result = sp.integrate(expr, (x, a_val, b_val))
                result_simplified = sp.simplify(result)
                if is_unsolved(result_simplified):
                    return None
                try:
                    result_eval = float(result_simplified.evalf())
                    return (
                        f"Definite Integral of {expr} from {a_val} to {b_val}:\n"
                        f"Step 1: Find indefinite integral\n"
                        f"∫{expr}dx = {indefinite} + C\n"
                        f"Step 2: Apply limits [{a_val}, {b_val}]\n"
                        f"Step 3: F({b_val}) - F({a_val})\n"
                        f"Exact Answer: {result_simplified}\n"
                        f"Numerical Value: {result_eval:.6f}"
                    )
                except:
                    return None
            else:
                expr_str = clean_expr(query, ["integrate", "integral", "integration",
                                              "antiderivative", "find", "the", "of"])
                expr = sp.sympify(expr_str, locals={"x": x})
                result = sp.integrate(expr, x)
                if is_unsolved(result):
                    return None
                return (
                    f"Integrating {expr}:\n"
                    f"Step 1: Apply integration rules\n"
                    f"Step 2: ∫{expr}dx = {result}\n"
                    f"Answer: {result} + C"
                )

        # Limit
        if "limit" in query_lower or "lim" in query_lower:
            match = re.search(r'limit of (.+?) as x approaches ([^\s]+)', query_lower)
            if match:
                expr_str = match.group(1).strip().replace("^", "**").replace("ln(", "log(")
                point = match.group(2).strip()
                expr = sp.sympify(expr_str, locals={"x": x})
                point_val = sp.sympify(point)
                result = sp.limit(expr, x, point_val)
                if is_unsolved(result):
                    return None
                return (
                    f"Finding limit of {expr} as x → {point_val}:\n"
                    f"Step 1: Substitute x = {point_val} in {expr}\n"
                    f"Step 2: Evaluate the expression\n"
                    f"Answer: {result}"
                )
            return None

        # Solve equation
        if any(w in query_lower for w in ["solve", "find x", "roots", "zeroes", "zeros"]):
            if "=" in query:
                parts = query.split("=")
                expr_str = f"({parts[0].replace('solve','').replace('Solve','').strip()}) - ({parts[1].strip()})"
                expr_str = expr_str.replace("^", "**")
            else:
                expr_str = clean_expr(query, ["solve", "find", "roots", "zeroes",
                                              "zeros", "equation", "the", "of"])
                if not expr_str:
                    return None
            expr = sp.sympify(expr_str, locals={"x": x})
            result = sp.solve(expr, x)
            if not result:
                return None
            try:
                factored = sp.factor(expr)
            except:
                factored = expr
            return (
                f"Solving {expr} = 0:\n"
                f"Step 1: Factor the expression\n"
                f"Factored form: {factored} = 0\n"
                f"Step 2: Find roots\n"
                f"Solutions: x = {result}"
            )

        # Graph plotting
        if any(w in query_lower for w in ["plot", "graph", "draw"]):
            expr_str = clean_expr(query, ["plot", "graph", "draw", "of", "the", "function"])
            expr = sp.sympify(expr_str, locals={"x": x})
            plot_function(expr, expr_str)
            return f"Graph of {expr_str} plotted successfully!"

        # Simplify / Expand / Factor
        if any(w in query_lower for w in ["simplify", "expand", "factor"]):
            expr_str = clean_expr(query, ["simplify", "expand", "factor", "the", "of"])
            expr = sp.sympify(expr_str, locals={"x": x})
            if "expand" in query_lower:
                result = sp.expand(expr)
                return (
                    f"Expanding {expr}:\n"
                    f"Step 1: Apply expansion rules\n"
                    f"Answer: {result}"
                )
            elif "factor" in query_lower:
                result = sp.factor(expr)
                return (
                    f"Factoring {expr}:\n"
                    f"Step 1: Find common factors\n"
                    f"Answer: {result}"
                )
            else:
                result = sp.simplify(expr)
                if is_unsolved(result):
                    return None
                return (
                    f"Simplifying {expr}:\n"
                    f"Step 1: Apply simplification rules\n"
                    f"Answer: {result}"
                )

        # Statistics
        if any(w in query_lower for w in ["mean", "median", "mode", "standard deviation", "variance"]):
            return handle_statistics(query)

        # Basic calculation
        clean = query.lower()
        for w in ["calculate", "what is", "what's", "solve", "find"]:
            clean = clean.replace(w, "")
        clean = clean.strip().replace("^", "**").replace("×", "*").replace("÷", "/").replace("ln(", "log(")
        result = sp.sympify(clean)
        result_eval = float(result.evalf())
        return f"Calculating {clean.strip()}:\nAnswer: {result_eval}"

    except:
        return None


def plot_function(expr, label):
    try:
        f = sp.lambdify(x, expr, "numpy")
        x_vals = np.linspace(-10, 10, 500)
        y_vals = f(x_vals)
        plt.figure(figsize=(8, 5))
        plt.plot(x_vals, y_vals, color="blue", linewidth=2, label=str(label))
        plt.axhline(0, color="black", linewidth=0.8)
        plt.axvline(0, color="black", linewidth=0.8)
        plt.grid(True, alpha=0.3)
        plt.title(f"Graph of {label}")
        plt.xlabel("x")
        plt.ylabel("f(x)")
        plt.legend()
        plt.tight_layout()
        plt.show()
    except Exception as e:
        print(f"Plot error: {e}")


def handle_statistics(query):
    try:
        numbers = list(map(float, re.findall(r'-?\d+\.?\d*', query)))
        if not numbers:
            return "Please provide numbers like: mean of 1 2 3 4 5"
        query_lower = query.lower()
        if "mean" in query_lower:
            result = np.mean(numbers)
            return (
                f"Mean of {numbers}:\n"
                f"Step 1: Sum all numbers = {sum(numbers)}\n"
                f"Step 2: Divide by count = {sum(numbers)}/{len(numbers)}\n"
                f"Answer: {result:.4f}"
            )
        elif "median" in query_lower:
            sorted_nums = sorted(numbers)
            result = np.median(numbers)
            return (
                f"Median of {numbers}:\n"
                f"Step 1: Sort numbers = {sorted_nums}\n"
                f"Step 2: Find middle value\n"
                f"Answer: {result:.4f}"
            )
        elif "standard deviation" in query_lower:
            result = np.std(numbers)
            return (
                f"Standard Deviation of {numbers}:\n"
                f"Step 1: Find mean = {np.mean(numbers):.4f}\n"
                f"Step 2: Find variance = {np.var(numbers):.4f}\n"
                f"Step 3: Take square root\n"
                f"Answer: {result:.4f}"
            )
        elif "variance" in query_lower:
            result = np.var(numbers)
            return (
                f"Variance of {numbers}:\n"
                f"Step 1: Find mean = {np.mean(numbers):.4f}\n"
                f"Step 2: Sum of squared differences / n\n"
                f"Answer: {result:.4f}"
            )
    except Exception as e:
        return f"Stats error: {e}"


if __name__ == "__main__":
    print("Math Engine ready! (Sympy -> WolframAlpha + Groq Steps -> Groq)")
    print("Type 'exit' to quit\n")
    while True:
        query = input("Enter query: ").strip()
        if query.lower() in ["exit", "quit"]:
            break
        result = solve_math(query)
        print(f"Answer:\n{result}\n")
