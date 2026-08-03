# Acerca de este proyecto

## Por qué existe este fork

Las luces DoHome normalmente se configuran mediante dirección IP. Esto resulta práctico para una conexión inicial, pero se vuelve frágil en redes donde DHCP puede asignar otra dirección después de reiniciar el router, renovar una concesión o reconectar el dispositivo. Una integración de Home Assistant que funcionaba puede perder la comunicación local aunque la misma lámpara física siga en la red.

Este proyecto se inició para resolver ese problema concreto sin cambiar el protocolo local de DoHome ni depender de un servicio en la nube. Evoluciona la integración original [mishamyrt/dohome_rgb](https://github.com/mishamyrt/dohome_rgb) tratando la dirección MAC de la lámpara como identidad de red persistente y la dirección IP como un detalle de conexión reemplazable.

## Principios de diseño

- Mantener el control local y la compatibilidad con `dohome-api`.
- Conservar el unique ID original derivado del hardware para que un cambio de IP no cree una segunda entidad.
- Guardar la MAC normalizada en el Device Registry de Home Assistant mediante el identificador oficial de conexión de red.
- Usar el descubrimiento DHCP de Home Assistant para actualizar la IP de dispositivos ya registrados.
- Recargar solo la config entry afectada después de un cambio de dirección, creando un cliente TCP nuevo sin recrear entidades manualmente.
- Evitar escaneos de red, `nmap` periódico, comandos shell directos y supuestos sobre caché ARP que no funcionan en todas las instalaciones de Home Assistant.
- Solicitar la MAC al usuario durante la configuración inicial cuando la API local del dispositivo no pueda proporcionarla de forma segura.

## Relación con el proyecto original

Este proyecto no es un reemplazo directo. Tiene su propio dominio, `dohome_rgb_mac`, lo que permite coexistir con `dohome_rgb` mientras los usuarios validan sus dispositivos y, si es necesario, trasladan automatizaciones. Se preservan la licencia MIT y los créditos originales.

El proyecto sigue centrado en los modelos compatibles con la integración original. El objetivo es proporcionar una identidad de red local fiable para esos dispositivos, no afirmar compatibilidad general con todos los productos de la marca DoHome.
