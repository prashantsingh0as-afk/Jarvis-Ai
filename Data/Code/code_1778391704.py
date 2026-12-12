def respond_to_phrase(phrase):
    if phrase.lower() == "you":
        code = """
print("Hello, World!")
x = 5
y = 10
print("The sum of x and y is:", x + y)
"""
        return code
    else:
        return "No code to write"

def main():
    phrase = input("Enter a phrase: ")
    response = respond_to_phrase(phrase)
    if response:
        print(response)

if __name__ == "__main__":
    main()