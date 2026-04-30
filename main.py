from utils.nexus import monitor, ignite

Fore, Style = ignite()

@monitor
def main():
    print(f'{Fore.GREEN}✔ Silo Doxarchives ativo e protegido!{Style.RESET_ALL}')

if __name__ == '__main__':
    main()
