def can_you_s(input_string):
    """
    Checks if the input string starts with 's'.
    
    Args:
        input_string (str): The input string to check.
    
    Returns:
        bool: True if the input string starts with 's', False otherwise.
    """
    return input_string.lower().startswith('s')

def main():
    input_string = input("Enter a string: ")
    if can_you_s(input_string):
        print("Yes, the string starts with 's'.")
    else:
        print("No, the string does not start with 's'.")

if __name__ == "__main__":
    main()