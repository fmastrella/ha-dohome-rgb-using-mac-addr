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

1. Informe o IP ou hostname atual, somente o MAC, ou selecione uma descoberta automática.
2. A **descoberta rápida** consulta o cache DHCP oficial e os `device_tracker` do Home Assistant e envia broadcasts UDP DoHome para cada interface IPv4 habilitada.
3. A **descoberta aprofundada** acrescenta uma busca TCP sob demanda pela porta DoHome `5555`. Ela usa concorrência e timeouts limitados, não executa shell ou Nmap e ignora automaticamente redes com mais de 1024 hosts.
4. Todo candidato precisa concluir o handshake DoHome, fornecer MAC e Hardware ID válidos e declarar um tipo de lâmpada compatível. Somente então ele aparece para confirmação.
5. Apenas com o MAC, a integração consulta as fontes rápidas e valida se o MAC de hardware retornado corresponde ao informado.
6. Se nenhuma lâmpada responder ao cadastro somente com MAC, é criada uma entry somente com MAC, que aguarda a próxima descoberta DHCP do Home Assistant para esse MAC.
7. Formatos como `AA:BB:CC:DD:EE:FF`, `aa-bb-cc-dd-ee-ff` e `aabbccddeeff` são normalizados pelo Home Assistant.
8. **Sub-rede IPv4 opcional:** se o Home Assistant estiver em uma VM ou container e detectar uma rede diferente, informe a sub-rede privada das lâmpadas em CIDR (por exemplo, `192.168.1.0/24`). Ela será incluída nos broadcasts DoHome nativos e na descoberta TCP aprofundada. Isso ajuda a diagnosticar a visibilidade da rede virtual, mas não contorna roteamento ou o isolamento do NAT da VirtualBox.

Após cada tentativa, a própria tela mostra quantos registros DHCP, rastreadores, broadcasts, respostas UDP, candidatos TCP, rejeições e lâmpadas foram encontrados.

### Como usar os campos de descoberta

- **Endereço IP ou hostname:** deixe em branco quando quiser que a integração localize a lâmpada. Preencha apenas se já souber o endereço atual dela.
- **Endereço MAC:** é opcional, mas recomendado quando disponível. Informe `AA:BB:CC:DD:EE:FF`, `aa-bb-cc-dd-ee-ff` ou `aabbccddeeff`; todos os formatos são aceitos.
- **Sub-rede IPv4 opcional:** normalmente deixe em branco. Se o Home Assistant estiver em uma rede NAT da VirtualBox ou o relatório não mostrar a LAN das lâmpadas, informe a rede das lâmpadas em formato CIDR, como `192.168.1.0/24`. Não informe apenas o IP de um dispositivo sem `/24` (ou sem o prefixo correto).
- **Descoberta automática rápida:** comece por ela. Ela consulta DHCP/rastreadores locais e envia broadcasts UDP DoHome.
- **Descoberta TCP aprofundada:** use-a junto da sub-rede opcional quando a descoberta rápida não encontrar nada. Ela testa a porta TCP `5555` nos endereços utilizáveis da sub-rede, com limites e timeouts. Uma `/24` examina até 254 hosts.

O campo de sub-rede serve somente para a descoberta. Ele não altera o Home Assistant, a VirtualBox, o roteador nem a configuração de rede da lâmpada.

### Diagnóstico do probe de protocolo

Para cada candidato TCP, a descoberta usa o mesmo handshake `APIClient.get_device_info()` da biblioteca `dohome-api` usado pela integração original: abre TCP na porta `5555`, envia `{"cmd":4}\r\n`, lê a resposta, confere os códigos de comando/resultado e interpreta o ID do dispositivo e o tipo de lâmpada compatível. O probe usa timeout de conexão de 2,5 segundos, timeout de leitura de 4,5 segundos e limite total de 8 segundos.

Com o log DEBUG ativado, a integração registra o IP de cada candidato, tempo TCP, resultado da escrita, resposta bruta limitada a 256 bytes, campos interpretados pelo parser e o motivo explícito da rejeição. O relatório conta separadamente timeouts de leitura, pacotes inválidos, respostas não suportadas, campos ausentes, erros de parsing, desconexões inesperadas, exceções da biblioteca e erros desconhecidos.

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
- **Descoberta de rede não encontrou lâmpadas:** tente a descoberta aprofundada. A busca rápida usa o cache DHCP e broadcasts direcionados para todas as interfaces selecionadas nas configurações de rede do Home Assistant; a aprofundada também testa a porta TCP `5555` nas sub-redes suportadas. Para detalhes adicionais, ative temporariamente:

  ```yaml
  logger:
    logs:
      custom_components.dohome_rgb_mac: debug
      dohome: debug
  ```

  Reinicie o Home Assistant, execute a descoberta novamente e consulte **Configurações → Sistema → Logs**. Os logs mostram cada fonte de candidatos, broadcasts, portas abertas, validação TCP e motivo de descarte; o MAC é mascarado.

## Desenvolvimento

Instale as dependências de teste e execute:

```sh
pytest
ruff check .
```

Os testes simulam a comunicação DoHome; uma lâmpada física não é necessária.

## Créditos e licença

Fork de [mishamyrt/dohome_rgb](https://github.com/mishamyrt/dohome_rgb), originalmente desenvolvido por Mikhael Khrustik. O componente original também agradece a Rave e ao [componente DoHome SmartArduino](https://github.com/SmartArduino/DoHome/tree/master/DoHome_HassAssistant_Component). Licenciado sob a [MIT License](LICENSE).
