from netgen_eda import display, display_bom, display_power, new_schematic, write_netlist

from userlib.esd import TVS_2CH
from userlib.leds import WS2812B
from userlib.mcu import STM32L053
from userlib.parts import Capacitor0603, Resistor0603_5k1
from userlib.regulator import LDO_3V3
from userlib.usb import USBC
from userlib.usb_uart import FT232

new_schematic("stm32_led_matrix_8x8")

J1 = USBC()
J1.VBUS.set_power(5.0, current_limit=3000)
J1.GND.set_power(0.0)

Rcc = Resistor0603_5k1()
Rcc.pin1 = J1.CC
Rcc.pin2 = J1.GND

U2 = LDO_3V3()
LDO_3V3.decoupling_alimentation(U2)
U2.VIN = J1.VBUS
U2.GND = J1.GND
U2.VOUT.set_power(3.3, current_limit=200)

U1 = STM32L053()
STM32L053.decoupling_alimentation(U1)
U1.VDD = U2.VOUT
U1.VSS = J1.GND
U1.VDD2 = U2.VOUT
U1.VSS2 = J1.GND
U1.VBAT = U2.VOUT
U1.NRST = U2.VOUT

U3 = FT232()
FT232.decoupling_alimentation(U3)
U3.VCC = J1.VBUS
U3.VCCIO = U2.VOUT
U3.GND = J1.GND
U3.AGND = J1.GND
U3.TEST = J1.GND

D3 = TVS_2CH()
J1.DP = U3.USBDP
J1.DM = U3.USBDM
J1.DP = D3.IO1
J1.DM = D3.IO2
D3.GND = J1.GND

U3.TXD = U1.USART2_RX
U3.RXD = U1.USART2_TX

LEDS = [WS2812B() for _ in range(64)]
LEDS[0].DIN = U1.PA0
for i in range(63):
    LEDS[i].DOUT = LEDS[i + 1].DIN
LEDS[-1].DOUT = "LED_OUT"
for led in LEDS:
    led.VDD = J1.VBUS
    led.GND = J1.GND
    c = Capacitor0603(value="100n", tol="10%", vrating="16V")
    c.pin1 = led.VDD
    c.pin2 = led.GND

display_power()
display_bom()
display()
write_netlist("stm32_led_matrix_8x8.kicad_net", format="sexpr")
