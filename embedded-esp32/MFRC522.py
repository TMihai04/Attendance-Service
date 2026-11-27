from machine import SPI, Pin
import time


class MFRC522:
    """Minimal SPI driver for RFID-RC522 (ISO14443A / 13.56 MHz) optimized for BLE coexistence."""
    OK = 0
    NOTAGERR = 1
    ERR = 2

    REQIDL = 0x26
    ANTICOLL = 0x93

    def __init__(self, spi: SPI, cs: Pin, rst: Pin):
        self.spi = spi
        self.cs = cs
        self.rst = rst
        self.cs.init(Pin.OUT, value=1)
        self.rst.init(Pin.OUT, value=1)
        self.init()

    def _wreg(self, reg: int, val: int):
        self.cs.off()
        self.spi.write(bytes([(reg << 1) & 0x7E, val & 0xFF]))
        self.cs.on()

    def _rreg(self, reg: int) -> int:
        self.cs.off()
        self.spi.write(bytes([((reg << 1) & 0x7E) | 0x80]))
        val = self.spi.read(1)
        self.cs.on()
        return val[0]

    def _sflags(self, reg: int, mask: int):
        self._wreg(reg, self._rreg(reg) | mask)

    def _cflags(self, reg: int, mask: int):
        self._wreg(reg, self._rreg(reg) & (~mask))

    def init(self):
        self.rst.off()
        time.sleep_ms(10)
        self.rst.on()
        time.sleep_ms(50)
        self._wreg(0x01, 0x0F)  # Soft Reset
        self._wreg(0x2A, 0x8D)  # TModeReg
        self._wreg(0x2B, 0x3E)  # TPrescalerReg
        self._wreg(0x2D, 10)    # TReloadRegL (redus de la 30 la 10 pentru a nu bloca BLE)
        self._wreg(0x2C, 0)     # TReloadRegH
        self._wreg(0x15, 0x40)  # TxASKReg (100% ASK)
        self._wreg(0x11, 0x3D)  # ModeReg (CRC 0x6363)
        if not (self._rreg(0x14) & 0x03):
            self._sflags(0x14, 0x03)

    def get_version(self) -> int:
        return self._rreg(0x37)

    def _tocard(self, cmd: int, send: list):
        recv = []
        bits = irq_en = wait_irq = 0
        stat = self.ERR

        if cmd == 0x0C:  # PCD_TRANSCEIVE
            irq_en = 0x77
            wait_irq = 0x30

        self._wreg(0x02, irq_en | 0x80)
        self._cflags(0x04, 0x80)
        self._sflags(0x0A, 0x80)
        self._wreg(0x01, 0x00)

        for c in send:
            self._wreg(0x09, c)
        self._wreg(0x01, cmd)

        if cmd == 0x0C:
            self._sflags(0x0D, 0x80)

        # Redus de la 200 la 40 iteratii (< 4ms timp de blocare SPI)
        i = 40
        while True:
            n = self._rreg(0x04)
            i -= 1
            if not ((i != 0) and not (n & 0x01) and not (n & wait_irq)):
                break

        self._cflags(0x0D, 0x80)

        if i:
            if (self._rreg(0x06) & 0x1B) == 0x00:
                stat = self.OK
                if n & irq_en & 0x01:
                    stat = self.NOTAGERR
                elif cmd == 0x0C:
                    n = self._rreg(0x0A)
                    lbits = self._rreg(0x0C) & 0x07
                    bits = (n - 1) * 8 + lbits if lbits else n * 8
                    if n == 0:
                        n = 1
                    elif n > 16:
                        n = 16
                    for _ in range(n):
                        recv.append(self._rreg(0x09))
            else:
                stat = self.ERR

        return stat, recv, bits

    def read_uid(self):
        self._wreg(0x0D, 0x07)
        stat, _, bits = self._tocard(0x0C, [self.REQIDL])
        if (stat != self.OK) or (bits != 0x10):
            return None

        self._wreg(0x0D, 0x00)
        stat, recv, _ = self._tocard(0x0C, [self.ANTICOLL, 0x20])
        if (stat != self.OK) or (len(recv) != 5):
            return None

        xor_calc = 0
        for i in range(4):
            xor_calc ^= recv[i]
        if xor_calc != recv[4]:
            return None

        uid_hex = "".join(f"{b:02X}" for b in recv[:4])
        return (uid_hex + "\n").encode("ascii")