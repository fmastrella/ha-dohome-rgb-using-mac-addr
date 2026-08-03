# DoHome RGB Using MAC Address

Integração customizada para o Home Assistant destinada a lâmpadas e fitas RGB DoHome compatíveis, com controle exclusivamente local. Este repositório é um fork de [mishamyrt/dohome_rgb](https://github.com/mishamyrt/dohome_rgb), preservando a licença MIT e os créditos originais.

Idiomas: [English](README.md) · [Português do Brasil](README.pt-BR.md) · [Español](README.es.md)

Leia [sobre este projeto](ABOUT.pt-BR.md) para conhecer a motivação do fork.

A diferença principal é a identidade de rede persistente: a integração armazena o endereço MAC da lâmpada e usa as descobertas DHCP do Home Assistant para atualizar automaticamente o último endereço IP conhecido. A integração original `dohome_rgb` e esta `dohome_rgb_mac` usam domínios diferentes, portanto podem ser instaladas simultaneamente durante os testes.

## Recursos

- Controle local usando `dohome-api`, sem nuvem ou telemetria.
- RGB, temperatura de branco, brilho, ligar/desligar, polling e novas tentativas de conexão.
- `unique_id` da entidade derivado do hardware, independente do IP.
- MAC normalizado, salvo na config entry e registrado no Device Registry.
- Atualização do IP por descoberta DHCP e recarga segura da config entry.
- Interface em inglês e português do Brasil, opções e diagnóstico.

## Requisitos e compatibilidade

- Home Assistant 2026.7 ou superior.
- Um dispositivo DoHome já conectado ao Wi-Fi, normalmente usando o aplicativo DoHome.
- Um modelo compatível com a integração original. Não há promessa de compatibilidade com todos os dispositivos DoHome.

Depois da configuração inicial do Wi-Fi, o controle é local pelo Home Assistant.

## Instalação

### HACS

No HACS, adicione este repositório como uma integração customizada:

```
https://github.com/fmastrella/ha-dohome-rgb-using-mac-addr
```

Baixe a integração, reinicie o Home Assistant e adicione **DoHome RGB Using MAC Address** em Configurações → Dispositivos e serviços.

### Manual

Copie `custom_components/dohome_rgb_mac` para `/config/custom_components/dohome_rgb_mac` e reinicie o Home Assistant.

## Configuração e descoberta do MAC

1. Informe o IP ou hostname atual da lâmpada, somente o endereço MAC, ou selecione **Descobrir lâmpadas DoHome na rede local**.
2. A descoberta de rede opcional envia um único broadcast UDP local DoHome, valida cada resposta por TCP e lista apenas tipos de lâmpada DoHome compatíveis. Ela nunca faz uma varredura de IPs da rede.
3. Apenas com o MAC, a integração usa a mesma descoberta UDP nativa e valida se o MAC de hardware retornado corresponde ao informado antes do cadastro.
4. Se nenhuma lâmpada responder ao cadastro somente com MAC, é criada uma entry somente com MAC, que aguarda a próxima descoberta DHCP do Home Assistant para esse MAC.
5. Encontre o MAC no roteador, no navegador DHCP do Home Assistant ou nos detalhes do dispositivo. Formatos comuns como `AA:BB:CC:DD:EE:FF`, `aa-bb-cc-dd-ee-ff` e `aabbccddeeff` são normalizados pelo Home Assistant.

O MAC não é exposto como uma entidade separada. Ele é registrado como conexão de rede do dispositivo no Device Registry.

## Comportamento com IP dinâmico

O manifest ativa a descoberta DHCP para dispositivos registrados. Quando o DHCP anunciar o MAC registrado em outro IP, a integração atualiza `CONF_HOST` pela API oficial da config entry e recarrega somente aquela entrada. O identificador de hardware da entidade e do dispositivo não muda; por isso o Home Assistant mantém o registro da entidade, nomes, histórico, áreas e automações.

Na primeira versão, a recarga é a estratégia escolhida: ela recria o cliente TCP no novo endereço sem manter estado de protocolo no IP antigo. Há uma proteção para não recarregar quando o endereço não mudou.

## Migração a partir da integração original

Não há migração automática porque esta integração usa outro domínio intencionalmente.

1. Instale esta integração junto com `dohome_rgb`.
2. Adicione a mesma lâmpada usando o endereço atual e o MAC.
3. Verifique o controle local e uma mudança de endereço DHCP.
4. Mova automações, caso o novo `entity_id` seja diferente na sua instalação.
5. Remova a integração original somente depois dos testes.

## Diagnóstico e solução de problemas

Baixe o diagnóstico na página da integração ao abrir uma issue. Ele contém o ID da entry, host atual, MAC parcial, estado da conexão, metadados não sensíveis e versão da integração. O MAC completo é mascarado; credenciais e tokens não são incluídos.

- **Dispositivo não encontrado / conexão recusada:** confirme que está ligado, acessível na mesma rede e que o endereço inicial está atualizado.
- **Timeout:** verifique o Wi-Fi e tente novamente. Uma lâmpada offline permanece como entidade indisponível e será testada novamente pelo polling.
- **MAC não encontrado:** informe-o manualmente a partir do roteador ou navegador DHCP.
- **Novo IP não aplicado:** confirme que a integração DHCP do Home Assistant está carregada e vê o lease do dispositivo. Uma alteração manual de IP estático não gera evento DHCP; atualize o host pelas opções da integração.

## Desenvolvimento

Instale as dependências de teste e execute:

```sh
pytest
ruff check .
```

Os testes simulam a comunicação DoHome; uma lâmpada física não é necessária.

## Créditos e licença

Fork de [mishamyrt/dohome_rgb](https://github.com/mishamyrt/dohome_rgb), originalmente desenvolvido por Mikhael Khrustik. O componente original também agradece a Rave e ao [componente DoHome SmartArduino](https://github.com/SmartArduino/DoHome/tree/master/DoHome_HassAssistant_Component). Licenciado sob a [MIT License](LICENSE).
