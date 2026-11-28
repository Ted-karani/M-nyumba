# register_paybill.py - register a Paybill with Safaricom, or (in the test environment) pretend a customer paid.
#   python3 register_paybill.py register 600584
#   python3 register_paybill.py simulate 600584 100 A1

# Import the tools we need
import sys

# Import our own files
import daraja_c2b


def main():
    args = sys.argv[1:]
    try:
        if len(args) == 2 and args[0] == "register":
            print(daraja_c2b.register(args[1]))
        elif len(args) == 4 and args[0] == "simulate":
            print(daraja_c2b.simulate(args[1], int(args[2]), args[3]))
        else:
            print("Use:  python3 register_paybill.py register SHORTCODE\n  or  python3 register_paybill.py simulate SHORTCODE AMOUNT ACCOUNT")
    except Exception as error:
        print("It did not work:", error)


main()