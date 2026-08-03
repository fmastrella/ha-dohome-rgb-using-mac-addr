# Sobre este projeto

## Por que este fork existe

Lâmpadas DoHome normalmente são configuradas pelo endereço IP. Isso é prático para a conexão inicial, mas se torna frágil em redes onde o DHCP pode atribuir outro endereço após reiniciar o roteador, renovar um lease ou reconectar o dispositivo. Uma integração que funcionava no Home Assistant pode então perder a comunicação local, embora a mesma lâmpada física ainda esteja na rede.

Este projeto foi iniciado para resolver esse problema específico sem mudar o protocolo local DoHome nem depender de um serviço em nuvem. Ele evolui a integração original [mishamyrt/dohome_rgb](https://github.com/mishamyrt/dohome_rgb) ao tratar o endereço MAC da lâmpada como sua identidade de rede persistente e o endereço IP como um detalhe de conexão substituível.

## Princípios de projeto

- Manter o controle local e a compatibilidade com `dohome-api`.
- Preservar o unique ID original derivado do hardware para que uma mudança de IP não crie uma segunda entidade.
- Armazenar o MAC normalizado no Device Registry do Home Assistant usando o identificador oficial de conexão de rede.
- Usar a descoberta DHCP do Home Assistant para atualizar o IP de dispositivos já registrados.
- Recarregar somente a config entry afetada após uma mudança de endereço, criando um novo cliente TCP sem recriar entidades manualmente.
- Evitar varreduras de rede, `nmap` periódico, comandos shell diretos e suposições sobre cache ARP que não funcionam em todas as instalações do Home Assistant.
- Solicitar o MAC ao usuário no cadastro inicial quando a API local do dispositivo não puder fornecê-lo com segurança.

## Relação com o projeto original

Este projeto não é uma substituição direta. Ele possui o próprio domínio, `dohome_rgb_mac`, permitindo coexistir com `dohome_rgb` enquanto usuários validam seus dispositivos e, se necessário, movem automações. A licença MIT e os créditos originais são preservados.

O foco continua nos modelos compatíveis com a integração original. O objetivo é fornecer uma identidade de rede local confiável para esses dispositivos, e não afirmar compatibilidade ampla com todos os produtos da marca DoHome.
