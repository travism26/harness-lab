package lab.springsandbox.domain;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class PassRateBoundaryTest {

    @Test
    void acceptsATotalOfOne() {
        assertEquals(100, new PassRate(1, 1).percent());
    }
}
