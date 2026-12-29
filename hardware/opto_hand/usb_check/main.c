/* Opto3D Rev C, STM32F103C8/CB, 8 MHz crystal. Read-only bench image.
   A single '?' requests a snapshot. No motor commands or emitter enable paths. */
#include "main.h"
#include <string.h>
#include <stdint.h>
#include "measure.h"

static USBD_HandleTypeDef usb;
extern PCD_HandleTypeDef hpcd;
static ADC_HandleTypeDef adc;
static uint8_t rx[64], tx[80];
static uint8_t coding[7] = {0x00, 0xc2, 0x01, 0, 0, 0, 8};
static volatile uint8_t pending;

static void outputs_off(void) {
    GPIOB->BRR = GPIO_PIN_12 | GPIO_PIN_13;
    GPIOA->BRR = GPIO_PIN_8;
    GPIOA->BSRR = GPIO_PIN_2; /* idle high toward X42S RX */
}
void Error_Handler(void) {
    __disable_irq();
    outputs_off();
    for (;;) { __WFI(); }
}
void HardFault_Handler(void) { Error_Handler(); }
void SysTick_Handler(void) { HAL_IncTick(); }
void USB_LP_CAN1_RX0_IRQHandler(void) { HAL_PCD_IRQHandler(&hpcd); }

static void clocks(void) {
    RCC_OscInitTypeDef osc = {0};
    osc.OscillatorType = RCC_OSCILLATORTYPE_HSE;
    osc.HSEState = RCC_HSE_ON;
    osc.HSEPredivValue = RCC_HSE_PREDIV_DIV1;
    osc.PLL.PLLState = RCC_PLL_ON;
    osc.PLL.PLLSource = RCC_PLLSOURCE_HSE;
    osc.PLL.PLLMUL = RCC_PLL_MUL9;
    if (HAL_RCC_OscConfig(&osc) != HAL_OK) Error_Handler();
    RCC_ClkInitTypeDef bus = {0};
    bus.ClockType = RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
    bus.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
    bus.AHBCLKDivider = RCC_SYSCLK_DIV1;
    bus.APB1CLKDivider = RCC_HCLK_DIV2;
    bus.APB2CLKDivider = RCC_HCLK_DIV1;
    if (HAL_RCC_ClockConfig(&bus,FLASH_LATENCY_2) != HAL_OK) Error_Handler();
    RCC_PeriphCLKInitTypeDef peri = {0};
    peri.PeriphClockSelection = RCC_PERIPHCLK_USB | RCC_PERIPHCLK_ADC;
    peri.UsbClockSelection = RCC_USBCLKSOURCE_PLL_DIV1_5;
    peri.AdcClockSelection = RCC_ADCPCLK2_DIV6;
    if (HAL_RCCEx_PeriphCLKConfig(&peri)!=HAL_OK) Error_Handler();
}

static void io(void) {
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    outputs_off();
    GPIO_InitTypeDef pin = {0};
    pin.Mode = GPIO_MODE_OUTPUT_PP;
    pin.Speed = GPIO_SPEED_FREQ_LOW;
    pin.Pin = GPIO_PIN_12 | GPIO_PIN_13;
    HAL_GPIO_Init(GPIOB,&pin);
    pin.Pin = GPIO_PIN_8 | GPIO_PIN_2;
    HAL_GPIO_Init(GPIOA,&pin);
    pin.Mode = GPIO_MODE_INPUT;
    pin.Pull = GPIO_NOPULL;
    pin.Pin = GPIO_PIN_0 | GPIO_PIN_1 | GPIO_PIN_3;
    HAL_GPIO_Init(GPIOA,&pin);
    pin.Pin = GPIO_PIN_1;
    HAL_GPIO_Init(GPIOB,&pin);
    pin.Pin = GPIO_PIN_4;
    pin.Mode = GPIO_MODE_ANALOG;
    HAL_GPIO_Init(GPIOA,&pin);
    /* Re-enumerate a Blue Pill with a fixed external pull-up on D+. */
    pin.Mode = GPIO_MODE_OUTPUT_OD;
    pin.Pin = GPIO_PIN_12;
    GPIOA->BRR = GPIO_PIN_12;
    HAL_GPIO_Init(GPIOA,&pin);
    HAL_Delay(25);
    pin.Mode = GPIO_MODE_INPUT;
    pin.Pin = GPIO_PIN_11 | GPIO_PIN_12;
    HAL_GPIO_Init(GPIOA,&pin);
}
static void adc_init(void) {
    __HAL_RCC_ADC1_CLK_ENABLE();
    adc.Instance = ADC1;
    adc.Init.ScanConvMode = ADC_SCAN_DISABLE;
    adc.Init.ContinuousConvMode = DISABLE;
    adc.Init.DiscontinuousConvMode = DISABLE;
    adc.Init.ExternalTrigConv = ADC_SOFTWARE_START;
    adc.Init.DataAlign = ADC_DATAALIGN_RIGHT;
    adc.Init.NbrOfConversion = 1;
    ADC_ChannelConfTypeDef cfg={0};
    cfg.Channel=ADC_CHANNEL_4;
    cfg.Rank=ADC_REGULAR_RANK_1;
    cfg.SamplingTime=ADC_SAMPLETIME_239CYCLES_5;
    if (HAL_ADC_Init(&adc)!=HAL_OK || HAL_ADC_ConfigChannel(&adc,&cfg)!=HAL_OK ||
        HAL_ADCEx_Calibration_Start(&adc)!=HAL_OK) Error_Handler();
}
static uint16_t sample(void) {
    uint32_t total=0;
    for(int i=0;i<16;i++) {
        if (HAL_ADC_Start(&adc)!=HAL_OK || HAL_ADC_PollForConversion(&adc,5)!=HAL_OK) Error_Handler();
        total+=HAL_ADC_GetValue(&adc);
        if(HAL_ADC_Stop(&adc)!=HAL_OK) Error_Handler();
    }
    return (uint16_t)((total+8)/16);
}
static int8_t on_init(void) {
    pending=0;
    USBD_CDC_SetTxBuffer(&usb,tx,0);
    USBD_CDC_SetRxBuffer(&usb,rx);
    return USBD_OK;
}
static int8_t on_deinit(void) {pending=0;return USBD_OK;}
static int8_t control(uint8_t cmd,uint8_t *p,uint16_t n) {
    if(n==7 && cmd==CDC_GET_LINE_CODING) memcpy(p,coding,7);
    if(n==7 && cmd==CDC_SET_LINE_CODING) memcpy(coding,p,7);
    return USBD_OK;
}
static int8_t receive(uint8_t *buf,uint32_t *n) {
    if (*n && *n<=sizeof(rx) && buf[0]=='?') pending=1;
    USBD_CDC_ReceivePacket(&usb);
    return USBD_OK;
}
static USBD_CDC_ItfTypeDef ops={on_init,on_deinit,control,receive};

int main(void) {
    HAL_Init();
    io();
    clocks();
    adc_init();
    if(USBD_Init(&usb,&VCP_Desc,0)!=USBD_OK ||
       USBD_RegisterClass(&usb,&USBD_CDC)!=USBD_OK ||
       USBD_CDC_RegisterInterface(&usb,&ops)!=USBD_OK ||
       USBD_Start(&usb)!=USBD_OK) Error_Handler();
    for(;;) {
        if(!pending) {__WFI();continue;}
        uint16_t raw=sample();
        __disable_irq();
        USBD_CDC_HandleTypeDef *h=(USBD_CDC_HandleTypeDef *)usb.pClassData;
        if (pending && usb.dev_state==USBD_STATE_CONFIGURED && h && !h->TxState) {
            unsigned size=snapshot(tx,raw,(GPIOB->IDR&GPIO_PIN_1)==0,
                                   !!(GPIOA->IDR&GPIO_PIN_0),!!(GPIOA->IDR&GPIO_PIN_1));
            USBD_CDC_SetTxBuffer(&usb,tx,size);
            if(USBD_CDC_TransmitPacket(&usb)==USBD_OK) pending=0;
        }
        __enable_irq();
    }
}
