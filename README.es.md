# DoHome RGB Using MAC Address

Integración personalizada para Home Assistant dirigida a luces y tiras RGB DoHome compatibles, con control completamente local. Este repositorio es un fork de [mishamyrt/dohome_rgb](https://github.com/mishamyrt/dohome_rgb) y conserva su licencia MIT y créditos originales.

Idiomas: [English](README.md) · [Português do Brasil](README.pt-BR.md) · [Español](README.es.md)

Lee [acerca de este proyecto](ABOUT.es.md) para conocer la motivación del fork.

La diferencia principal es la identidad de red persistente: la integración guarda la dirección MAC de la lámpara y usa los descubrimientos DHCP de Home Assistant para actualizar automáticamente la última dirección IP conocida. La integración original `dohome_rgb` y esta `dohome_rgb_mac` usan dominios distintos, por lo que pueden instalarse juntas durante las pruebas.

## Funciones

- Control local mediante `dohome-api`, sin nube ni telemetría.
- RGB, temperatura de blanco, brillo, encendido/apagado, sondeo y reconexión.
- `unique_id` de entidad derivado del hardware e independiente de la IP.
- MAC normalizada, guardada en la config entry y registrada en el Device Registry.
- Actualización de IP mediante descubrimiento DHCP y recarga segura de la config entry.
- Interfaz, opciones y diagnóstico en inglés y portugués brasileño.

## Requisitos y compatibilidad

- Home Assistant 2026.7 o posterior.
- Un dispositivo DoHome ya conectado a Wi-Fi, normalmente mediante la aplicación DoHome.
- Un modelo compatible con la integración original. No se garantiza la compatibilidad con todos los dispositivos DoHome.

Tras la configuración inicial de Wi-Fi, el control es local desde Home Assistant.

## Instalación

### HACS

En HACS, añade este repositorio como integración personalizada:

```
https://github.com/fmastrella/ha-dohome-rgb-using-mac-addr
```

Descarga la integración, reinicia Home Assistant y añade **DoHome RGB Using MAC Address** desde Ajustes → Dispositivos y servicios.

### Manual

Copia `custom_components/dohome_rgb_mac` a `/config/custom_components/dohome_rgb_mac` y reinicia Home Assistant.

## Configuración y detección de MAC

1. Introduce la IP o el nombre de host actual, solo la MAC, o selecciona la detección automática.
2. La **detección rápida** consulta la caché DHCP oficial y los estados `device_tracker` de Home Assistant y envía broadcasts DoHome por cada interfaz IPv4 habilitada.
3. La **detección profunda** añade una búsqueda TCP bajo demanda del puerto DoHome `5555`. Usa concurrencia y tiempos de espera limitados, no ejecuta shell ni Nmap y omite redes con más de 1024 hosts.
4. Cada candidato debe completar el handshake DoHome, proporcionar MAC y Hardware ID válidos y declarar un tipo de lámpara compatible antes de mostrarse para confirmación.
5. Con solo la MAC, la integración consulta las fuentes rápidas y verifica que la MAC de hardware devuelta coincida.
6. Si ninguna lámpara responde al registro solo con MAC, se crea una entry solo con MAC que espera el próximo descubrimiento DHCP de Home Assistant para esa MAC.
7. Los formatos habituales, como `AA:BB:CC:DD:EE:FF`, `aa-bb-cc-dd-ee-ff` y `aabbccddeeff`, se normalizan mediante Home Assistant.
8. **Subred IPv4 opcional:** si Home Assistant está en una VM o contenedor y detecta una red diferente, introduce la subred privada de las lámparas en CIDR (por ejemplo, `192.168.1.0/24`). Se añadirá a los broadcasts DoHome nativos y a la detección TCP profunda. Esto ayuda a diagnosticar la visibilidad de la red virtual, pero no evita el enrutamiento ni el aislamiento NAT de VirtualBox.

Después de cada intento, el formulario muestra registros DHCP, rastreadores, broadcasts, respuestas UDP, candidatos TCP, rechazos y lámparas validadas.

### Cómo usar los campos de detección

- **Dirección IP o nombre de host:** déjalo vacío cuando quieras que la integración localice la lámpara. Rellénalo solo si ya conoces su dirección actual.
- **Dirección MAC:** es opcional, pero recomendable si la conoces. Introduce `AA:BB:CC:DD:EE:FF`, `aa-bb-cc-dd-ee-ff` o `aabbccddeeff`; se aceptan todos los formatos.
- **Subred IPv4 opcional:** normalmente déjala vacía. Si Home Assistant se ejecuta en una red NAT de VirtualBox o el informe no muestra la LAN de las lámparas, introduce la red de las lámparas en notación CIDR, por ejemplo `192.168.1.0/24`. No introduzcas solo la IP de un dispositivo sin `/24` (o sin el prefijo correcto).
- **Detección automática rápida:** empieza por aquí. Consulta DHCP/rastreadores locales y envía broadcasts UDP DoHome.
- **Detección TCP profunda:** úsala junto con la subred opcional cuando la detección rápida no encuentre nada. Prueba el puerto TCP `5555` en las direcciones utilizables de la subred, con límites y tiempos de espera. Una `/24` examina hasta 254 hosts.

El campo de subred sirve únicamente para la detección. No modifica Home Assistant, VirtualBox, el router ni la configuración de red de la lámpara.

La MAC no se expone como entidad independiente. Se registra como conexión de red del dispositivo en el Device Registry.

## Comportamiento con IP dinámica

El manifest habilita el descubrimiento DHCP para dispositivos registrados. Cuando DHCP anuncie la MAC registrada con otra IP, la integración actualiza `CONF_HOST` mediante la API oficial de config entries y recarga solo esa entrada. El identificador de hardware de la entidad y del dispositivo no cambia; por ello Home Assistant conserva el registro de entidad, nombres, historial, áreas y automatizaciones.

En la primera versión, la recarga es la estrategia elegida: vuelve a crear el cliente TCP en la dirección nueva sin conservar estado de protocolo en la IP anterior. Hay una protección para no recargar si la dirección no cambió.

## Migración desde la integración original

No existe migración automática porque esta integración usa un dominio distinto intencionalmente.

1. Instala esta integración junto con `dohome_rgb`.
2. Añade la misma lámpara con su dirección actual y MAC.
3. Comprueba el control local y un cambio de dirección DHCP.
4. Mueve las automatizaciones si el nuevo `entity_id` difiere en tu instalación.
5. Elimina la integración original solo después de las pruebas.

## Diagnóstico y solución de problemas

Descarga el diagnóstico desde la página de la integración al abrir una incidencia. Incluye el ID de la entry, host actual, MAC parcial, estado de conexión, metadatos no sensibles y versión de integración. La MAC completa se oculta; no se incluyen credenciales ni tokens.

- **Dispositivo no encontrado / conexión rechazada:** confirma que esté encendido, accesible en la misma red y que la dirección inicial sea correcta.
- **Tiempo de espera:** comprueba el Wi-Fi e inténtalo de nuevo. Una lámpara fuera de línea seguirá como entidad no disponible y se reintentará mediante sondeo.
- **MAC no encontrada:** introdúcela manualmente desde el router o navegador DHCP.
- **La nueva IP no se aplica:** confirma que la integración DHCP de Home Assistant esté cargada y vea el lease del dispositivo. Un cambio manual de IP estática no genera un evento DHCP; actualiza el host en las opciones de la integración.
- **La detección de red no encontró lámparas:** prueba la detección profunda. La búsqueda rápida usa la caché DHCP y broadcasts dirigidos para todas las interfaces seleccionadas en Home Assistant; la profunda también comprueba el puerto TCP `5555` en las subredes compatibles. Para más detalle, activa temporalmente:

  ```yaml
  logger:
    logs:
      custom_components.dohome_rgb_mac: debug
      dohome: debug
  ```

  Reinicia Home Assistant, ejecuta la detección de nuevo y abre **Ajustes → Sistema → Registros**. Los mensajes muestran fuentes de candidatos, broadcasts, puertos abiertos, validación TCP y motivos de descarte; las MAC se ocultan.

## Desarrollo

Instala las dependencias de prueba y ejecuta:

```sh
pytest
ruff check .
```

Las pruebas simulan la comunicación DoHome; no se necesita una lámpara física.

## Créditos y licencia

Fork de [mishamyrt/dohome_rgb](https://github.com/mishamyrt/dohome_rgb), desarrollado originalmente por Mikhael Khrustik. El componente original también acredita a Rave y al [componente DoHome de SmartArduino](https://github.com/SmartArduino/DoHome/tree/master/DoHome_HassAssistant_Component). Licenciado bajo la [MIT License](LICENSE).
